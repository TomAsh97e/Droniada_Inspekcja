/*
 * i2c_bus.h — wspólna magistrala I2C1 (PB8/PB9): MPU6050 + kompas QMC5883L.
 *
 * Wszystkie transakcje w trakcie pracy idą łańcuchem w przerwaniach:
 *   INT MPU6050 (200 Hz) -> odczyt IMU 14 B -> status kompasu 1 B
 *   -> (jeśli nowa próbka) dane kompasu 6 B -> magistrala wolna.
 * Dzięki temu dwie transakcje nigdy się nie nakładają, a pętla główna
 * nie dotyka magistrali (poza odzyskiwaniem po błędzie).
 */
#ifndef I2C_BUS_H
#define I2C_BUS_H

#include <stdint.h>

typedef struct {
    volatile uint32_t errors;         /* błędy HAL I2C (wszystkie urządzenia) */
    volatile uint32_t last_err_code;  /* hi2c1.ErrorCode przy ostatnim błędzie */
    uint32_t recoveries;              /* odblokowania magistrali + ponowna inicjalizacja */
} i2c_bus_status_t;

void i2c_bus_start(void);             /* po imu_init()/mag_init(): włącza łańcuch w przerwaniach */
void i2c_bus_stop(void);              /* wyłącza łańcuch i odblokowuje magistralę (przed ponownym skanem) */
void i2c_bus_service(void);           /* pętla główna: odzyskiwanie po błędzie */
const i2c_bus_status_t *i2c_bus_status(void);

#endif /* I2C_BUS_H */
