# Etap 1 — MPU6050 — wyniki (2026-11-20)

Podłączenie: GY-521 VCC→3V3, GND, SCL→PB8, SDA→PB9, AD0→GND, INT→PA0. Podciąganie na module: ~3,1 kΩ (SDA–VCC).
Konfiguracja: 200 Hz (SMPLRT_DIV=4), DLPF_CFG=3 (44/42 Hz), ±4 g (8192 LSB/g), ±500 °/s (65,5 LSB/°/s).
Osie na module: Y wzdłuż rzędu pinów, X wzdłuż krótszego boku.

| Test | Wynik | Kryterium |
|---|---|---|
| Skan I2C / WHO_AM_I | [68] / 0x68, imu=ok | ✓ |
| Regresja etapu 0 | 1176,7 kB/s, 0 luk/CRC | ✓ |
| Częstotliwość | 199,64 Hz, rozrzut odstępów 0,3 µs rms | 192–208 Hz, < 50 µs |
| Zgubione próbki (60 s) | 0 (11 979 próbek), ovr/drop/i2c_err/rec = 0 | 0 |
| Akcelerometr w spoczynku | x=+0,140 y=−0,010 z=−0,950 g, \|a\|=0,960 g, szum 2,2 mg | \|a\| 1,00 ± 0,05 |
| Bias żyroskopu | x=−2,56 y=−1,29 z=+0,72 °/s | < 20 °/s |
| Szum żyroskopu | 0,033–0,038 °/s rms | < 0,15 °/s |
| Temperatura | 27,7 °C | 15–50 °C |
| Podgląd + bryła 3D (imu_view, imu_cube) | osie i kierunki obrotów zgodne z nadrukiem — potwierdzone przez użytkownika | zgodne |
| Obroty 90° (imu_test rotate x/y/z) | wyniki liczbowe do uzupełnienia | 90 ± 3° |

Uwagi:
- Pojedynczy błąd I2C (przed poprawką) blokował magistralę — od 288bbbe firmware ją odblokowuje (9 impulsów SCL + STOP + ponowny init), status: i2c_ec, rec.
- Podczas testu oś Z wskazywała w dół (moduł do góry nogami) i ~8° przechyłu — do ustalenia przy montażu (etap 3).
