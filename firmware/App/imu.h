/*
 * imu.h — MPU6050 na I2C1 (PB8/PB9), przerwanie data ready na PA0.
 * Konfiguracja: 200 Hz, DLPF 44/42 Hz, akcelerometr ±4 g, żyroskop ±500 °/s.
 * Odczyty w trakcie pracy wykonuje i2c_bus.c (łańcuch w przerwaniach).
 */
#ifndef IMU_H
#define IMU_H

#include <stdint.h>

#define IMU_I2C_ADDR       0x68u      /* AD0 = GND */
#define IMU_WHO_AM_I_OK    0x68u
#define IMU_REG_DATA       0x3Bu      /* ACCEL_XOUT_H */
#define IMU_RAW_LEN        14u        /* ACCEL_XOUT_H .. GYRO_ZOUT_L */

/* Wynik inicjalizacji */
typedef enum {
    IMU_OK = 0,
    IMU_ERR_NOT_INIT,     /* jeszcze nie próbowano */
    IMU_ERR_NOACK,        /* brak odpowiedzi pod 0x68 */
    IMU_ERR_WHOAMI,       /* odpowiada, ale WHO_AM_I != 0x68 (klon?) */
    IMU_ERR_CONFIG        /* zapisane rejestry nie zgadzają się przy odczycie */
} imu_result_t;

/* Jedna próbka z przerwania */
typedef struct {
    uint32_t t_us;                 /* czas zbocza INT, TIM2 1 MHz */
    uint32_t n;                    /* numer przerwania data ready (luki = zgubione) */
    uint8_t  raw[IMU_RAW_LEN];     /* surowe rejestry, big-endian jak w MPU6050 */
} imu_sample_t;

typedef struct {
    imu_result_t result;
    uint8_t  who_am_i;
    volatile uint32_t irq_count;   /* przerwania data ready */
    volatile uint32_t overruns;    /* INT przyszło, gdy nie dało się odczytać próbki */
    volatile uint32_t dropped;     /* bufor próbek pełny */
} imu_status_t;

imu_result_t imu_init(void);       /* blokująco; magistrala musi być wolna */
int  imu_pop(imu_sample_t *out);   /* 1 = jest próbka, 0 = brak */
const imu_status_t *imu_status(void);

/* Dla i2c_bus.c (kontekst przerwania) */
uint32_t imu_isr_count(void);      /* zwraca numer bieżącego INT i zwiększa licznik */
void imu_isr_push(uint32_t t_us, uint32_t n, const uint8_t *raw);
void imu_isr_overrun(void);

#endif /* IMU_H */
