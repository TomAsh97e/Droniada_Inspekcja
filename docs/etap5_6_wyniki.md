# Etapy 5 i 6 — 4 × INMP441 na SAI1 A i B: ZALICZONE (2026-12-04)

Firmware: commit a079ba4 (+ AFSDET/LFSDET bloku B tylko liczone).
SAI1 A Master RX (PE6 = SD_A), SAI1 B synchroniczny Slave RX (PE3 = SD_B),
oba I2S Standard 24/32 bity, 2 sloty, 16 kHz; DMA1 Stream0 (A) i Stream1 (B)
kołowe do D2 SRAM1, B startuje przed A. Dioda PE3: rezystor wylutowany.

Podłączenie: L/R wszystkich modułów = GND (na stałe na płytce). WS mikrofonów
2 i 4 przez negator SN74HC04N (pin 1 ← PE4, pin 2 → WS; nieużywane wejścia
do GND; GND bramki obowiązkowo — bez niego serie śmieci w slocie 1).
Kanały: 0 = M1 (A slot 0), 1 = M2 (A slot 1), 2 = M3 (B slot 0), 3 = M4 (B slot 1).

## `mic_test.py --mics 4 rest -t 30` (przed montażem na kartonie)
| Pomiar | Wynik |
|---|---|
| zegar SAI1 / MCKDIV / Fs(MCU) | 49 152 000 Hz / 6 / 16000,000 Hz (0 ppm) |
| start DMA A i B, błędy SAI, b_fserr | 0x0, 0, 0 |
| synchronizacja B − A | max 1 słowo |
| ciągłość | 1906 bloków, 0 zgubionych próbek |
| szum M1 / M2 / M3 / M4 | −53,8 / −54,0 / −54,4 / −54,1 dBFS, 0 błędów bitów |

Po montażu na kartonie (prostokąt 107,5 × 93 mm, `tools/array_geom.py`):
wszystkie 4 kanały żywe, poziomy −49,6…−51,1 dBFS (głośny pokój), 0 zgubionych próbek.

## Kalibracja negatora `array_cal.py -t 10 --height 60` (zamiast testów `pair`)
| Pomiar | Wynik | Kryterium |
|---|---|---|
| rozrzut poziomów 4 mikrofonów | 0,4 dB | ≤ 3 dB |
| reszta dopasowania 6 par | 0,066 próbki | ≤ 0,1 |
| odchylenie telefonu od pionu | 8,5° | ≤ 10° |
| **przesunięcie M2, M4 (negator)** | **−0,508 próbki (−31,7 us)** | 0,3…0,7 |

Wynik w `tools/array_cal.json`.

## Problemy po drodze
- Moduł INMP441 uszkodzony (VDD w złym rzędzie / zasilanie pasożytnicze przez SCK/WS) — odłożony.
- HAL w trybie slave włącza AFSDET/LFSDET i przy starcie zegarów bloku A przerywał DMA bloku B —
  przerwania wyłączone, zdarzenia tylko liczone (`b_fserr`).
- Auto-DFU czasem nie wchodzi (płytka znika z USB) — ręcznie B0 + NR.
