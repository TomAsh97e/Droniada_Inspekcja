/*
 * mag.h — kompas z modułu MicoAir M10 Ultra.
 * Etap 2a: rozpoznanie układu po adresie i ID.
 * Etap 2b: sterownik QMC5883L (0x0D): ciągły pomiar 100 Hz, zakres ±8 Gs,
 *          OSR 512. Odczyty wykonuje i2c_bus.c po każdym odczycie MPU6050.
 */
#ifndef MAG_H
#define MAG_H

#include <stdint.h>

#define MAG_I2C_ADDR     0x0Du      /* QMC5883L */
#define MAG_REG_DATA     0x00u      /* X LSB, X MSB, Y LSB, Y MSB, Z LSB, Z MSB */
#define MAG_REG_STATUS   0x06u
#define MAG_RAW_LEN      6u
#define MAG_STATUS_DRDY  0x01u      /* nowe dane */
#define MAG_STATUS_OVL   0x02u      /* przekroczony zakres na którejś osi */
#define MAG_STATUS_DOR   0x04u      /* pominięte dane (czytamy za wolno) */

typedef enum {
    MAG_NONE = 0,     /* żaden znany adres kompasu nie odpowiada */
    MAG_UNKNOWN,      /* adres odpowiada, ale ID nie pasuje do oczekiwanego */
    MAG_QMC5883L,     /* 0x0D, rejestr 0x0D = 0xFF */
    MAG_QMC5883P,     /* 0x2C, rejestr 0x00 = 0x80 */
    MAG_IST8310,      /* 0x0E (0x0C..0x0F), rejestr 0x00 = 0x10 */
    MAG_HMC5883L      /* 0x1E, rejestry 0x0A..0x0C = 'H','4','3' */
} mag_type_t;

typedef enum {
    MAG_INIT_NONE = 0,  /* nie próbowano / brak układu */
    MAG_INIT_OK,
    MAG_INIT_NODRV,     /* rozpoznany układ bez sterownika */
    MAG_INIT_ERR        /* błąd zapisu lub kontroli rejestrów */
} mag_init_t;

typedef struct {
    mag_type_t type;
    uint8_t    addr;      /* adres 7-bitowy, 0 = brak */
    uint8_t    id[3];     /* odczytane bajty ID (do diagnostyki) */
    uint8_t    id_len;
    mag_init_t init;
    volatile uint32_t count;       /* odebrane próbki */
    volatile uint32_t overflows;   /* próbki z flagą OVL */
    volatile uint32_t skipped;     /* próbki z flagą DOR */
    volatile uint32_t dropped;     /* bufor pełny */
} mag_info_t;

typedef struct {
    uint32_t t_us;        /* czas wykrycia nowej próbki (TIM2, 1 us) */
    uint32_t n;           /* numer próbki */
    int16_t  x, y, z;     /* surowe LSB, 3000 LSB/Gs przy ±8 Gs */
    uint8_t  status;      /* rejestr 0x06 */
} mag_sample_t;

/* found / n — wynik skanu I2C */
void mag_identify(const uint8_t *found, uint8_t n);
mag_init_t mag_init(void);         /* blokująco; magistrala musi być wolna */
int  mag_is_ready(void);           /* czy dołączać kompas do łańcucha odczytów */
int  mag_pop(mag_sample_t *out);
const mag_info_t *mag_info(void);
const char *mag_type_name(mag_type_t t);
const char *mag_init_name(mag_init_t r);

/* Dla i2c_bus.c (kontekst przerwania) */
void mag_isr_push(uint32_t t_us, const uint8_t *raw, uint8_t status);

#endif /* MAG_H */
