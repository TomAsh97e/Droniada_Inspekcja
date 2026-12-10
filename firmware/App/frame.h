/*
 * frame.h — ramki binarne STM32 -> PC (wersja protokołu v0, etap 0)
 *
 * Układ ramki (wszystkie pola little-endian):
 *   offset  rozmiar  pole
 *   0       1        SYNC0 = 0xA5
 *   1       1        SYNC1 = 0x5A
 *   2       1        typ ramki (FRAME_TYPE_*)
 *   3       1        flagi (na razie 0)
 *   4       2        N = długość danych w bajtach
 *   6       4        seq: numer ramki; od etapu 4 numer próbki audio
 *   10      N        dane
 *   10+N    2        CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF)
 *                    liczone z bajtów 2 .. 9+N (bez bajtów SYNC)
 *
 * Format może zostać doprecyzowany w etapie 8 (po konsultacji).
 */
#ifndef FRAME_H
#define FRAME_H

#include <stdint.h>

#define FRAME_SYNC0      0xA5u
#define FRAME_SYNC1      0x5Au
#define FRAME_HDR_LEN    10u
#define FRAME_CRC_LEN    2u
#define FRAME_OVERHEAD   (FRAME_HDR_LEN + FRAME_CRC_LEN)

/* Typy ramek. Kolejne czujniki dostaną kolejne numery. */
#define FRAME_TYPE_TEST  0x01u   /* etap 0: test przepustowości USB */
#define FRAME_TYPE_IMU   0x10u   /* etap 1: MPU6050, dane: u32 t_us + 7 × int16
                                    (ax, ay, az, temp, gx, gy, gz — surowe LSB),
                                    seq = numer przerwania data ready */
#define FRAME_TYPE_MAG   0x20u   /* etap 2: QMC5883L, dane: u32 t_us + 3 × int16
                                    (mx, my, mz — surowe LSB, 3000 LSB/Gs) + u8 status
                                    + u8 0, seq = numer próbki kompasu */
#define FRAME_TYPE_AUDIO 0x30u   /* etap 4/6: SAI1 A+B (slots = 4 kanały: mik. 1..4), dane: u32 first_sample + u32 t_us
                                    + u16 frames + u8 slots + u8 bits (24), potem
                                    frames × slots × int32 (przeplot, znak rozszerzony),
                                    seq = numer bloku */

/* Wskaźnik na pole danych ramki budowanej w buforze buf. */
#define FRAME_PAYLOAD(buf) ((buf) + FRAME_HDR_LEN)

/* Musi być wywołane raz przed użyciem crc16_ccitt (buduje tablicę). */
void crc16_init(void);

/* CRC-16/CCITT-FALSE; crc = 0xFFFF na początek. */
uint16_t crc16_ccitt(const uint8_t *data, uint32_t len, uint16_t crc);

/*
 * Uzupełnia nagłówek i CRC ramki, której dane (len bajtów) leżą już
 * pod FRAME_PAYLOAD(buf). Zwraca całkowitą długość ramki w bajtach.
 */
uint32_t frame_finalize(uint8_t *buf, uint8_t type, uint32_t seq, uint16_t len);

#endif /* FRAME_H */
