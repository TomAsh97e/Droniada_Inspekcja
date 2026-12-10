/*
 * Test na PC: frame.c (ten sam kod co w STM32) generuje ramki na stdout,
 * a test_frames.py sprawdza, czy parser Pythona je akceptuje.
 */
#include <stdio.h>
#include <string.h>
#include "frame.h"

int main(void)
{
    static uint8_t buf[FRAME_OVERHEAD + 2048];
    crc16_init();

    /* wektor kontrolny CRC-16/CCITT-FALSE: "123456789" -> 0x29B1 */
    uint16_t c = crc16_ccitt((const uint8_t *)"123456789", 9, 0xFFFF);
    fprintf(stderr, "crc(123456789)=0x%04X\n", c);
    if (c != 0x29B1) return 1;

    for (uint32_t seq = 0; seq < 100; seq++) {
        uint16_t len = (uint16_t)((seq * 37u) % 2049u);
        for (uint16_t i = 0; i < len; i++) FRAME_PAYLOAD(buf)[i] = (uint8_t)(seq + i);
        uint32_t n = frame_finalize(buf, FRAME_TYPE_TEST, seq, len);
        fwrite(buf, 1, n, stdout);
    }
    return 0;
}
