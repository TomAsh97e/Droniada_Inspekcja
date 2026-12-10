/*
 * mag.c — rozpoznanie kompasu i sterownik QMC5883L.
 * Konfiguracja wzorowana na sterowniku ArduPilot (ciągły pomiar, ±8 Gs, OSR 512).
 */
#include "mag.h"
#include "main.h"
#include "i2c.h"

#define I2C_TIMEOUT_MS 10u

/* Rejestry QMC5883L */
#define REG_CTRL1        0x09u
#define REG_CTRL2        0x0Au
#define REG_SETRESET     0x0Bu
#define VAL_CTRL1        0x19u     /* OSR=512 (00) | RNG=±8 Gs (01) | ODR=100 Hz (10) | MODE=ciągły (01) */
#define VAL_SOFT_RST     0x80u
#define VAL_SETRESET     0x01u     /* okres SET/RESET — zalecane przez producenta */

#define RING_LEN         16u       /* 160 ms przy 100 Hz */

static mag_info_t info;
static mag_sample_t ring[RING_LEN];
static volatile uint32_t ring_head, ring_tail;
static volatile uint8_t ready;

static int present(const uint8_t *found, uint8_t n, uint8_t addr)
{
    for (uint8_t i = 0; i < n; i++) {
        if (found[i] == addr) {
            return 1;
        }
    }
    return 0;
}

static int read_id(uint8_t addr, uint8_t reg, uint8_t len)
{
    info.addr = addr;
    info.id_len = len;
    return HAL_I2C_Mem_Read(&hi2c1, (uint16_t)(addr << 1), reg, I2C_MEMADD_SIZE_8BIT,
                            info.id, len, I2C_TIMEOUT_MS) == HAL_OK;
}

void mag_identify(const uint8_t *found, uint8_t n)
{
    info.type = MAG_NONE;
    info.addr = 0;
    info.id_len = 0;

    if (present(found, n, 0x0Du)) {                       /* QMC5883L */
        if (read_id(0x0Du, 0x0Du, 1)) {
            info.type = (info.id[0] == 0xFFu) ? MAG_QMC5883L : MAG_UNKNOWN;
        }
    } else if (present(found, n, 0x2Cu)) {                /* QMC5883P */
        if (read_id(0x2Cu, 0x00u, 1)) {
            info.type = (info.id[0] == 0x80u) ? MAG_QMC5883P : MAG_UNKNOWN;
        }
    } else if (present(found, n, 0x1Eu)) {                /* HMC5883L */
        if (read_id(0x1Eu, 0x0Au, 3)) {
            info.type = (info.id[0] == 'H' && info.id[1] == '4' && info.id[2] == '3')
                        ? MAG_HMC5883L : MAG_UNKNOWN;
        }
    } else {
        for (uint8_t a = 0x0Cu; a <= 0x0Fu; a++) {         /* IST8310 (adres zależny od pinów) */
            if (a != 0x0Du && present(found, n, a)) {
                if (read_id(a, 0x00u, 1)) {
                    info.type = (info.id[0] == 0x10u) ? MAG_IST8310 : MAG_UNKNOWN;
                }
                break;
            }
        }
    }
}

static int reg_write(uint8_t reg, uint8_t val)
{
    return HAL_I2C_Mem_Write(&hi2c1, MAG_I2C_ADDR << 1, reg, I2C_MEMADD_SIZE_8BIT,
                             &val, 1, I2C_TIMEOUT_MS) == HAL_OK ? 0 : -1;
}

mag_init_t mag_init(void)
{
    ready = 0;
    if (info.type == MAG_NONE) {
        return info.init = MAG_INIT_NONE;
    }
    if (info.type != MAG_QMC5883L) {
        return info.init = MAG_INIT_NODRV;   /* sterownik tylko dla rozpoznanego QMC5883L */
    }

    int err = 0;
    err |= reg_write(REG_CTRL2, VAL_SOFT_RST);
    HAL_Delay(10);
    err |= reg_write(REG_SETRESET, VAL_SETRESET);
    err |= reg_write(REG_CTRL1, VAL_CTRL1);

    uint8_t c1 = 0, sr = 0;
    err |= HAL_I2C_Mem_Read(&hi2c1, MAG_I2C_ADDR << 1, REG_CTRL1, I2C_MEMADD_SIZE_8BIT,
                            &c1, 1, I2C_TIMEOUT_MS) != HAL_OK;
    err |= HAL_I2C_Mem_Read(&hi2c1, MAG_I2C_ADDR << 1, REG_SETRESET, I2C_MEMADD_SIZE_8BIT,
                            &sr, 1, I2C_TIMEOUT_MS) != HAL_OK;
    if (err || c1 != VAL_CTRL1 || sr != VAL_SETRESET) {
        return info.init = MAG_INIT_ERR;
    }
    ring_head = ring_tail = 0;
    ready = 1;
    return info.init = MAG_INIT_OK;
}

int mag_is_ready(void)
{
    return ready;
}

int mag_pop(mag_sample_t *out)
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

void mag_isr_push(uint32_t t_us, const uint8_t *raw, uint8_t status)
{
    uint32_t n = info.count++;
    if (status & MAG_STATUS_OVL) info.overflows++;
    if (status & MAG_STATUS_DOR) info.skipped++;

    uint32_t head = ring_head;
    if (head - ring_tail >= RING_LEN) {
        info.dropped++;
        return;
    }
    mag_sample_t *s = &ring[head % RING_LEN];
    s->t_us = t_us;
    s->n = n;
    s->x = (int16_t)(raw[0] | (raw[1] << 8));    /* QMC5883L: little-endian */
    s->y = (int16_t)(raw[2] | (raw[3] << 8));
    s->z = (int16_t)(raw[4] | (raw[5] << 8));
    s->status = status;
    __DMB();
    ring_head = head + 1u;
}

const mag_info_t *mag_info(void)
{
    return &info;
}

const char *mag_type_name(mag_type_t t)
{
    switch (t) {
    case MAG_QMC5883L: return "qmc5883l";
    case MAG_QMC5883P: return "qmc5883p";
    case MAG_IST8310:  return "ist8310";
    case MAG_HMC5883L: return "hmc5883l";
    case MAG_UNKNOWN:  return "unknown";
    default:           return "none";
    }
}

const char *mag_init_name(mag_init_t r)
{
    switch (r) {
    case MAG_INIT_OK:    return "ok";
    case MAG_INIT_NODRV: return "nodrv";
    case MAG_INIT_ERR:   return "err";
    default:             return "none";
    }
}
