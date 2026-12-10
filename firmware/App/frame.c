/*
 * frame.c — budowanie ramek binarnych i CRC-16/CCITT-FALSE.
 * Kod bez zależności od HAL, żeby dało się go przetestować na PC.
 */
#include "frame.h"

static uint16_t crc_table[256];

void crc16_init(void)
{
    /* Tablica dla wielomianu 0x1021 (bez odbić bitów) */
    for (uint32_t i = 0; i < 256u; i++) {
        uint16_t c = (uint16_t)(i << 8);
        for (int b = 0; b < 8; b++) {
            c = (c & 0x8000u) ? (uint16_t)((c << 1) ^ 0x1021u) : (uint16_t)(c << 1);
        }
        crc_table[i] = c;
    }
}

uint16_t crc16_ccitt(const uint8_t *data, uint32_t len, uint16_t crc)
{
    /* Jeden odczyt z tablicy na bajt: ~1 % CPU przy 1 MB/s na 480 MHz */
    while (len--) {
        crc = (uint16_t)((crc << 8) ^ crc_table[((crc >> 8) ^ *data++) & 0xFFu]);
    }
    return crc;
}

uint32_t frame_finalize(uint8_t *buf, uint8_t type, uint32_t seq, uint16_t len)
{
    buf[0] = FRAME_SYNC0;
    buf[1] = FRAME_SYNC1;
    buf[2] = type;
    buf[3] = 0;                          /* flagi */
    buf[4] = (uint8_t)(len & 0xFFu);
    buf[5] = (uint8_t)(len >> 8);
    buf[6] = (uint8_t)(seq & 0xFFu);
    buf[7] = (uint8_t)(seq >> 8);
    buf[8] = (uint8_t)(seq >> 16);
    buf[9] = (uint8_t)(seq >> 24);

    /* CRC z bajtów od typu do końca danych (bez SYNC) */
    uint16_t crc = crc16_ccitt(&buf[2], (uint32_t)(FRAME_HDR_LEN - 2u) + len, 0xFFFFu);
    buf[FRAME_HDR_LEN + len]      = (uint8_t)(crc & 0xFFu);
    buf[FRAME_HDR_LEN + len + 1u] = (uint8_t)(crc >> 8);

    return FRAME_OVERHEAD + len;
}
