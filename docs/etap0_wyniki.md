# Etap 0 — wyniki (2026-11-20) — ZALICZONY

Sprzęt: WeAct MiniSTM32H743, STM32H743VIT6 rev V (REV_ID 0x2003), HSE 25 MHz (YXC 25000).
Wgrywanie: USB DFU (B0 + NR), `tools/flash_dfu.sh`.

| Test | Wynik | Kryterium |
|---|---|---|
| Dioda PE3 | ~1 Hz | 60 ± 1 / min |
| Enumeracja USB | 0483:5740, /dev/mikrofony → ttyACM0 | jest |
| Status | dev=0x450 rev=0x2003(V) SYSCLK=480 MHz HCLK=240 MHz PCLK1=120 MHz | zgodne |
| Przepustowość (4 przebiegi × 60 s, ostatni po ponownym podłączeniu) | 1176,4–1176,7 kB/s | ≥ 400 kB/s |
| Luki / CRC / licznik | 0 / 0 / 0 (≈34 270 ramek na przebieg) | 0 |
| Zegar MCU vs PC | +3,5 / +1,9 / +1,1 / −2,3 ppm (±0,3) | ±500 ppm |

Wnioski:
- USB FS daje ~1177 kB/s → zapas 4,6× dla 4 kan. × 16 kHz × 32 bit, 1,53× dla 48 kHz.
- Kwarc HSE w granicach kilku ppm względem zegara PC.
- Pierwszy przebieg pokazał fałszywe +853 ppm — błąd pomiaru w skrypcie (odczyt po 64 KB), poprawione w 1cf251d.
