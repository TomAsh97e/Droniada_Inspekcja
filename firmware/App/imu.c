/*
 * imu.c — MPU6050: konfiguracja (blokująco) i bufor kołowy próbek.
 * Odczyty sterowane przerwaniem INT wykonuje i2c_bus.c.
 */
#include "imu.h"
#include "main.h"
#include "i2c.h"

#include <string.h>

#define MPU_HAL_ADDR      (IMU_I2C_ADDR << 1)  /* HAL chce adres przesunięty o 1 bit */
#define I2C_TIMEOUT_MS    10u

/* Rejestry MPU6050 (dokument RM-MPU-6000A) */
#define REG_SMPLRT_DIV    0x19u
#define REG_CONFIG        0x1Au
#define REG_GYRO_CONFIG   0x1Bu
#define REG_ACCEL_CONFIG  0x1Cu
#define REG_INT_PIN_CFG   0x37u
#define REG_INT_ENABLE    0x38u
#define REG_PWR_MGMT_1    0x6Bu
#define REG_WHO_AM_I      0x75u

/* Wartości konfiguracji */
#define VAL_SMPLRT_DIV    4u      /* 1 kHz / (1 + 4) = 200 Hz (przy włączonym DLPF) */
#define VAL_CONFIG        0x03u   /* DLPF_CFG=3: akcel. 44 Hz, żyro 42 Hz, opóźnienie ~5 ms */
#define VAL_GYRO_CONFIG   0x08u   /* FS_SEL=1: ±500 °/s, 65,5 LSB/(°/s) */
#define VAL_ACCEL_CONFIG  0x08u   /* AFS_SEL=1: ±4 g, 8192 LSB/g */
#define VAL_INT_PIN_CFG   0x10u   /* aktywne wysokie, push-pull, impuls 50 us, kasowanie przy odczycie */
#define VAL_INT_ENABLE    0x01u   /* DATA_RDY_EN */

#define RING_LEN          32u     /* 160 ms zapasu przy 200 Hz */

static imu_status_t st = { .result = IMU_ERR_NOT_INIT };

static imu_sample_t ring[RING_LEN];
static volatile uint32_t ring_head, ring_tail;   /* head: przerwanie, tail: pętla główna */

static int reg_write(uint8_t reg, uint8_t val)
{
    return HAL_I2C_Mem_Write(&hi2c1, MPU_HAL_ADDR, reg, I2C_MEMADD_SIZE_8BIT,
                             &val, 1, I2C_TIMEOUT_MS) == HAL_OK ? 0 : -1;
}

static int reg_read(uint8_t reg, uint8_t *buf, uint16_t len)
{
    return HAL_I2C_Mem_Read(&hi2c1, MPU_HAL_ADDR, reg, I2C_MEMADD_SIZE_8BIT,
                            buf, len, I2C_TIMEOUT_MS) == HAL_OK ? 0 : -1;
}

imu_result_t imu_init(void)
{
    uint8_t v;

    if (reg_read(REG_WHO_AM_I, &v, 1) != 0) {
        return st.result = IMU_ERR_NOACK;
    }
    st.who_am_i = v;
    if (v != IMU_WHO_AM_I_OK) {
        /* Inny układ (np. MPU6500 = 0x70): nie konfigurujemy w ciemno */
        return st.result = IMU_ERR_WHOAMI;
    }

    int err = 0;
    err |= reg_write(REG_PWR_MGMT_1, 0x80u);   /* reset układu */
    HAL_Delay(100);
    err |= reg_write(REG_PWR_MGMT_1, 0x01u);   /* wybudzenie, zegar: PLL z żyroskopu X */
    HAL_Delay(10);
    err |= reg_write(REG_CONFIG, VAL_CONFIG);
    err |= reg_write(REG_SMPLRT_DIV, VAL_SMPLRT_DIV);
    err |= reg_write(REG_GYRO_CONFIG, VAL_GYRO_CONFIG);
    err |= reg_write(REG_ACCEL_CONFIG, VAL_ACCEL_CONFIG);
    err |= reg_write(REG_INT_PIN_CFG, VAL_INT_PIN_CFG);

    /* Kontrola: odczyt rejestrów 0x19..0x1C */
    uint8_t chk[4];
    err |= reg_read(REG_SMPLRT_DIV, chk, sizeof chk);
    if (err != 0 || chk[0] != VAL_SMPLRT_DIV || chk[1] != VAL_CONFIG ||
        chk[2] != VAL_GYRO_CONFIG || chk[3] != VAL_ACCEL_CONFIG) {
        return st.result = IMU_ERR_CONFIG;
    }

    ring_head = ring_tail = 0;
    if (reg_write(REG_INT_ENABLE, VAL_INT_ENABLE) != 0) {
        return st.result = IMU_ERR_CONFIG;
    }
    return st.result = IMU_OK;
}

int imu_pop(imu_sample_t *out)
{
    uint32_t tail = ring_tail;
    if (tail == ring_head) {
        return 0;
    }
    *out = ring[tail % RING_LEN];
    __DMB();
    ring_tail = tail + 1u;
    return 1;
}

const imu_status_t *imu_status(void)
{
    return &st;
}

/* --- wywoływane z i2c_bus.c w przerwaniu --- */

uint32_t imu_isr_count(void)
{
    return st.irq_count++;
}

void imu_isr_overrun(void)
{
    st.overruns++;
}

void imu_isr_push(uint32_t t_us, uint32_t n, const uint8_t *raw)
{
    uint32_t head = ring_head;
    if (head - ring_tail >= RING_LEN) {
        st.dropped++;
        return;
    }
    imu_sample_t *s = &ring[head % RING_LEN];
    s->t_us = t_us;
    s->n = n;
    memcpy(s->raw, raw, IMU_RAW_LEN);
    __DMB();
    ring_head = head + 1u;
}
