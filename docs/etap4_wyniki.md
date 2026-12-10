# Etap 4 — mikrofon 1 (INMP441) na SAI1 A: ZALICZONY (2026-11-27)

Firmware: commit 316ffd7. SAI1 A Master RX, I2S Standard, 24 bity w slocie 32,
2 sloty, PLL3 = 49,152 MHz (DIVM3 5, DIVN3 108, FRACN3 1101, DIVP3 11),
MCKDIV 6 przy MCK oversampling (×512) = dokładnie 16 kHz. DMA1 Stream0 kołowe
do D2 SRAM1 (0x30000000), pierścień 16 bloków × 256 ramek (256 ms),
unieważnianie D-cache przed odczytem bloku.

Podłączenie: VDD z LDO 3,3 V, SCK → PE5, WS → PE4 (na razie bez 33 Ω),
SD → PE6 (wewnętrzny pull-down), L/R → GND (slot 0).

## `mic_test.py rest -t 10` (cisza)
| Pomiar | Wynik |
|---|---|
| zegar SAI1 | 49 152 000 Hz, MCKDIV 6 |
| Fs wg MCU (TIM2) | 16000,000 Hz (0,0 ppm) |
| Fs wg PC | 15999,98 Hz (−1 ppm) |
| zgubione próbki / a_ovr / sai_err / a_drop | 0 / 0 / 0 / 0 (656 bloków) |
| szum mikrofonu 1 | −72,0 dBFS (cicho), −56,3 dBFS (z hałasem w pokoju) |
| slot 1 bez mikrofonu | same zera |

## `mic_test.py tone -f 1000 -t 5`
| Pomiar | Wynik |
|---|---|
| szczyt | 1000,0 Hz |
| odstęp od mediany widma | 63,0 dB |
| poziom | −55,3 dBFS ≈ 65 dB SPL (telefon cicho; próg −50 dBFS zależy od głośności telefonu, nie od mikrofonu — zaakceptowano) |

Wizualnie (`mic_view.py`) i odsłuch nagrania: sygnał reaguje poprawnie, nagranie czyste (potwierdzone przez użytkownika).

## Poprawki w trakcie
- Blokująca reinicjalizacja I2C (~110 ms) gubiła 6–7 bloków przy buforze 2 × 16 ms
  → pierścień 16 bloków (256 ms): po błędzie I2C `a_ovr = 0`.
- Auto-DFU przestało działać: znacznik w AXI SRAM ginął przy resecie (odczyt dawał
  wartość pozostawioną przez bootloader) → znacznik w RTC_BKP0R; 2 próby z rzędu OK.

## Regresja
- cdc_test throughput: ZALICZONY (zegar −4,2 ± 4,3 ppm)
- mag_test rest: ZALICZONY
- imu_test rest: |a| = 0,941 g przy kryterium 1,00 ± 0,05 (w etapie 1: 0,960) — przesunięcie zera
  osi Z MPU6050 (karta: do ±80 mg), dane IMU bez zmian; do decyzji: szersze kryterium albo kalibracja w etapie 3.

## Otwarte
- Pierwsza inicjalizacja MPU6050 po starcie nie udaje się (scans=2) — naprawia ją ponowny skan po 2 s.
