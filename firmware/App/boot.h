/*
 * boot.h — wejście w bootloader systemowy (USB DFU) na komendę z PC,
 * bez naciskania B0 + NR. Wywołanie boot_early_check() musi być pierwszą
 * instrukcją main() (main.c: USER CODE BEGIN 1).
 */
#ifndef BOOT_H
#define BOOT_H

#include <stdint.h>

#define BOOT_TRACE_N 4
typedef struct {
    uint32_t sig, count, requests;
    struct { uint32_t magic, vtor, rsr; } h[BOOT_TRACE_N];   /* h[0] = bieżący start */
} boot_trace_t;

void boot_early_check(void);
const volatile boot_trace_t *boot_trace(void);   /* main.c: USER CODE BEGIN 1 */
void boot_request_dfu(void);   /* zapisuje znacznik i resetuje MCU */

#endif /* BOOT_H */
