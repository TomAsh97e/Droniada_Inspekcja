/*
 * i2c_bus.c — kolejność transakcji na I2C1 i callbacki HAL (EXTI, I2C).
 *
 * Wszystkie transakcje startują z przerwań o tym samym priorytecie (EXTI0,
 * I2C1_EV, I2C1_ER = 0), więc nie mogą się wzajemnie przerwać w połowie.
 */
#include "i2c_bus.h"
#include "imu.h"
#include "mag.h"
#include "main.h"
#include "i2c.h"
#include "tim.h"

#define OVR_RECOVER   3u          /* tyle odmów z rzędu = magistrala zablokowana */

/* Piny I2C1 (ustalony pinout) — tylko do odblokowywania magistrali */
#define SCL_PORT      GPIOB
#define SCL_PIN       GPIO_PIN_8
#define SDA_PORT      GPIOB
#define SDA_PIN       GPIO_PIN_9

typedef enum { OWN_IDLE = 0, OWN_IMU, OWN_MAG_STATUS, OWN_MAG_DATA } owner_t;

static i2c_bus_status_t st;
static volatile uint8_t  enabled;          /* łańcuch w przerwaniach aktywny */
static volatile owner_t  owner;
static volatile uint8_t  need_recover;
static volatile uint32_t consec_ovr;

static volatile uint8_t  imu_pending;      /* INT przyszło, gdy magistrala była zajęta */
static uint32_t imu_t_us, imu_n;           /* czas i numer INT dla bieżącego odczytu */
static uint32_t pend_t_us, pend_n;

static uint8_t  imu_buf[IMU_RAW_LEN];
static uint8_t  mag_status_buf;
static uint8_t  mag_buf[MAG_RAW_LEN];
static uint32_t mag_t_us;

/* --- start transakcji (kontekst przerwania) --- */

static void bus_idle(void);

static void start_imu(uint32_t t, uint32_t n)
{
    if (HAL_I2C_Mem_Read_IT(&hi2c1, IMU_I2C_ADDR << 1, IMU_REG_DATA, I2C_MEMADD_SIZE_8BIT,
                            imu_buf, IMU_RAW_LEN) == HAL_OK) {
        owner = OWN_IMU;
        imu_t_us = t;
        imu_n = n;
    } else {
        imu_isr_overrun();
        consec_ovr++;
        owner = OWN_IDLE;
    }
}

static void start_mag_status(void)
{
    mag_t_us = TIM2->CNT;
    if (HAL_I2C_Mem_Read_IT(&hi2c1, MAG_I2C_ADDR << 1, MAG_REG_STATUS, I2C_MEMADD_SIZE_8BIT,
                            &mag_status_buf, 1) == HAL_OK) {
        owner = OWN_MAG_STATUS;
    } else {
        bus_idle();
    }
}

static void start_mag_data(void)
{
    if (HAL_I2C_Mem_Read_IT(&hi2c1, MAG_I2C_ADDR << 1, MAG_REG_DATA, I2C_MEMADD_SIZE_8BIT,
                            mag_buf, MAG_RAW_LEN) == HAL_OK) {
        owner = OWN_MAG_DATA;
    } else {
        bus_idle();
    }
}

/* Koniec łańcucha: jeśli w międzyczasie przyszło INT, od razu czytamy IMU */
static void bus_idle(void)
{
    owner = OWN_IDLE;
    if (imu_pending && enabled) {
        imu_pending = 0;
        start_imu(pend_t_us, pend_n);
    }
}

void HAL_GPIO_EXTI_Callback(uint16_t GPIO_Pin)
{
    if (GPIO_Pin != MPU_INT_Pin || !enabled) {
        return;
    }
    uint32_t t = TIM2->CNT;                  /* znacznik czasu zbocza INT, 1 us */
    uint32_t n = imu_isr_count();

    if (owner == OWN_IDLE) {
        start_imu(t, n);
    } else if (!imu_pending) {
        imu_pending = 1;                     /* poczeka na koniec bieżącej transakcji */
        pend_t_us = t;
        pend_n = n;
    } else {
        imu_isr_overrun();                   /* już jedna próbka czeka: tę tracimy */
        consec_ovr++;
    }
}

void HAL_I2C_MemRxCpltCallback(I2C_HandleTypeDef *hi2c)
{
    if (hi2c != &hi2c1) {
        return;
    }
    switch (owner) {
    case OWN_IMU:
        consec_ovr = 0;
        imu_isr_push(imu_t_us, imu_n, imu_buf);
        if (mag_is_ready()) {
            start_mag_status();
        } else {
            bus_idle();
        }
        break;
    case OWN_MAG_STATUS:
        if (mag_status_buf & MAG_STATUS_DRDY) {
            start_mag_data();
        } else {
            bus_idle();
        }
        break;
    case OWN_MAG_DATA:
        mag_isr_push(mag_t_us, mag_buf, mag_status_buf);
        bus_idle();
        break;
    default:
        bus_idle();
        break;
    }
}

void HAL_I2C_ErrorCallback(I2C_HandleTypeDef *hi2c)
{
    if (hi2c != &hi2c1) {
        return;
    }
    st.errors++;
    st.last_err_code = hi2c->ErrorCode;
    need_recover = 1;                        /* naprawa w pętli głównej */
    owner = OWN_IDLE;
}

/* --- pętla główna --- */

static void delay_us(uint32_t us)
{
    uint32_t t0 = TIM2->CNT;
    while ((uint32_t)(TIM2->CNT - t0) < us) { }
}

/*
 * Odblokowanie: jeśli układ podrzędny trzyma SDA w stanie niskim (przerwana
 * transakcja), podajemy do 9 impulsów SCL i warunek STOP, potem MX_I2C1_Init.
 */
static void bus_recover_pins(void)
{
    GPIO_InitTypeDef g = {0};

    HAL_I2C_DeInit(&hi2c1);                  /* wyłącza też piny AF i przerwania */

    HAL_GPIO_WritePin(SCL_PORT, SCL_PIN, GPIO_PIN_SET);
    HAL_GPIO_WritePin(SDA_PORT, SDA_PIN, GPIO_PIN_SET);
    g.Mode  = GPIO_MODE_OUTPUT_OD;
    g.Pull  = GPIO_NOPULL;
    g.Speed = GPIO_SPEED_FREQ_LOW;
    g.Pin   = SCL_PIN;
    HAL_GPIO_Init(SCL_PORT, &g);
    g.Pin   = SDA_PIN;
    HAL_GPIO_Init(SDA_PORT, &g);             /* OD + stan 1 = SDA puszczone, da się czytać */
    delay_us(5);

    for (int i = 0; i < 9 && HAL_GPIO_ReadPin(SDA_PORT, SDA_PIN) == GPIO_PIN_RESET; i++) {
        HAL_GPIO_WritePin(SCL_PORT, SCL_PIN, GPIO_PIN_RESET);
        delay_us(5);
        HAL_GPIO_WritePin(SCL_PORT, SCL_PIN, GPIO_PIN_SET);
        delay_us(5);
    }
    /* STOP: SDA 0 -> 1 przy SCL = 1 */
    HAL_GPIO_WritePin(SCL_PORT, SCL_PIN, GPIO_PIN_RESET);
    delay_us(5);
    HAL_GPIO_WritePin(SDA_PORT, SDA_PIN, GPIO_PIN_RESET);
    delay_us(5);
    HAL_GPIO_WritePin(SCL_PORT, SCL_PIN, GPIO_PIN_SET);
    delay_us(5);
    HAL_GPIO_WritePin(SDA_PORT, SDA_PIN, GPIO_PIN_SET);
    delay_us(5);

    MX_I2C1_Init();                          /* piny z powrotem jako I2C1 AF4 */
}

void i2c_bus_start(void)
{
    owner = OWN_IDLE;
    imu_pending = 0;
    consec_ovr = 0;
    enabled = (imu_status()->result == IMU_OK);   /* łańcuch napędza INT z MPU6050 */
}

void i2c_bus_stop(void)
{
    enabled = 0;
    HAL_Delay(2);                            /* niech skończy się bieżąca transakcja */
    bus_recover_pins();
    owner = OWN_IDLE;
    imu_pending = 0;
}

/* Gdy czujniki w ogóle nie odpowiadają (np. odpięty przewód), ponowny skan
   robi app.c co 2 s — tutaj tylko naprawa po błędzie w trakcie pracy. */
void i2c_bus_service(void)
{
    if (!need_recover && consec_ovr < OVR_RECOVER) {
        return;
    }
    enabled = 0;
    bus_recover_pins();
    need_recover = 0;
    st.recoveries++;
    imu_init();                              /* blokująco, ~110 ms */
    mag_init();
    i2c_bus_start();
}

const i2c_bus_status_t *i2c_bus_status(void)
{
    return &st;
}
