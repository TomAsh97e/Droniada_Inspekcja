# Droniada – Inspekcja: moduł nasłuchu pod drona

Moduł podwieszany na linkach pod dronem, który ma:

1. **wyznaczać kierunek do źródła dźwięku** z macierzy 4 mikrofonów,
2. **przeliczać go na układ świata** na podstawie orientacji płyty (IMU + kompas),
3. **rozpoznawać rodzaj dźwięku** modelem AI działającym lokalnie na Arduino UNO Q.

> **Stan na 11.12.2026:** akwizycja z 4 mikrofonów działa i jest skalibrowana. Algorytm kierunku jest napisany
> i sprawdzony na danych syntetycznych, ale **nie ma jeszcze udanego testu na prawdziwym dźwięku**.
> Dane odbiera na razie PC, UNO Q nie jest jeszcze podłączone.

## Architektura

```mermaid
flowchart LR
    M["4 × INMP441<br/>16 kHz, 24 bity"] -->|"SAI1 A+B, DMA"| S["STM32H743<br/>akwizycja, znaczniki czasu"]
    N["74HC04<br/>odwrócony WS dla M2, M4"] --- M
    I["MPU6050, 200 Hz"] -->|I2C1| S
    K["QMC5883L, 100 Hz"] -->|I2C1| S
    S -->|"USB CDC, ramki z CRC"| P["PC z Ubuntu (teraz)<br/>testy, kierunek dźwięku"]
    S -.->|"plan: ten sam protokół"| U["Arduino UNO Q, Linux<br/>odbiór, model AI"]
```

| Element | Wybrane rozwiązanie |
|---|---|
| MCU | WeAct MiniSTM32H743 (480 MHz); STM32 tylko zbiera dane, obliczenia są po stronie odbiornika |
| Mikrofony | 4 × INMP441 w prostokącie 107,5 × 93 mm; SAI1 A = master (M1, M2), SAI1 B = synchroniczny slave (M3, M4) |
| Orientacja | MPU6050 + kompas QMC5883L z modułu MicoAir M10 Ultra (GPS z tego modułu nieużywany) |
| Transmisja | USB CDC, ramki binarne z numerem i CRC-16; audio zajmuje ok. 257 kB/s z dostępnych ok. 1177 kB/s |
| Kierunek | GCC-PHAT dla 6 par mikrofonów + SRP-PHAT na siatce azymut 1° × elewacja 5° |
| Zasilanie (projekt) | 2S Li-ion → LDO 3,3 V z filtrem RC dla mikrofonów; osobno przetwornica 5 V dla STM32, kompasu i UNO Q |

**Ustalony pinout:** PE5 = SCK, PE4 = WS, PE6 = SD M1/M2, PE3 = SD M3/M4, PB8/PB9 = I2C1, PA0 = przerwanie MPU6050,
PA11/PA12 = USB. Schemat z opisem: [docs/schemat_polaczen.pdf](docs/schemat_polaczen.pdf) (z 1.12, sprzed podłączenia M3/M4;
późniejsze zmiany: LDO to LD1117V33C, bramka to SN74HC04N).

## Przebyta droga

| Etap | Zakres | Stan | Najważniejszy wynik |
|---|---|---|---|
| 0 | Zegar, USB CDC, protokół ramek | ✅ | 1177 kB/s, 0 błędów ([wyniki](docs/etap0_wyniki.md)) |
| 1 | MPU6050 | ✅ | 199,6 Hz, 0 zgubionych próbek w 60 s ([wyniki](docs/etap1_wyniki.md)) |
| 2 | Kompas QMC5883L | 🟡 | odczyt 100 Hz działa; brak wyników kalibracji i testu kursu |
| 3 | Fuzja IMU + kompas | ⬜ | odłożona, priorytet dostały mikrofony |
| 4 | Mikrofon 1 | ✅ | dokładnie 16 kHz, 0 zgubionych próbek ([wyniki](docs/etap4_wyniki.md)) |
| 5–6 | Mikrofony 2–4 | ✅ | 4 kanały zsynchronizowane, 0 błędów bitów ([wyniki](docs/etap5_6_wyniki.md)) |
| 7 | Kierunek dźwięku | 🟡 | na danych syntetycznych błąd ≤ 0,6°; pierwsza próba na sprzęcie nie wykryła dźwięku |
| 8 | Wszystkie czujniki naraz | ⬜ | |
| 9 | Arduino UNO Q | ⬜ | wybrana koncepcja zasilania i łącza |

### Rozwiązane problemy

- **Moduły INMP441 mają L/R na stałe zwarte do masy**, więc dwa mikrofony na jednej linii nadawałyby w tym samym slocie.
  M2 i M4 dostają WS przez negator 74HC04. Wynikające z tego przesunięcie zmierzono (−0,508 próbki)
  i jest uwzględniane w obliczeniach.
- **HAL przerywał DMA bloku SAI B** przy starcie zegarów bloku A. Te przerwania są wyłączone, a zdarzenia tylko liczone.
- **Błąd I2C blokował magistralę czujników.** Firmware sam ją odblokowuje i ponownie inicjalizuje czujniki.
- **Odblokowywanie I2C (ok. 110 ms) gubiło audio.** Bufor DMA powiększono z 32 do 256 ms i straty zniknęły.
- **Wgrywanie przez USB (DFU) na komendę przestało działać**, bo znacznik w RAM ginął przy resecie. Przeniesiono go do rejestru RTC.
- **Błędy w okablowaniu:** brak masy negatora dawał śmieci w kanale, a po błędnym podłączeniu zasilania jeden mikrofon
  przestał nadawać i został wymieniony.

### Znane ograniczenia

- Firmware wysyła albo audio, albo IMU + kompas, jeszcze nie jednocześnie.
- MPU6050 pokazuje w spoczynku 0,94–0,96 g zamiast 1 g, potrzebna kalibracja.
- Pierwsza inicjalizacja MPU6050 po starcie się nie udaje; naprawia ją automatyczna ponowna próba po 2 s.
- Płaski układ mikrofonów nie odróżnia dźwięku znad płyty od dźwięku spod niej.
- Wgrywanie na komendę czasem zawodzi i trzeba ręcznie wejść w tryb DFU.

## Plany

1. **Dokończyć etap 7:** test 8 kierunków na prawdziwym dźwięku, cel: błąd ≤ 15°, średnio ≤ 10°.
2. **Podłączyć UNO Q:** sprawdzić przetwornicę 5 V i ochronę przed prądem zwrotnym z USB, uruchomić port USB w trybie host,
   odebrać ciągły strumień audio bez strat. Zapasowe łącze: UART.
3. **Dokończyć orientację:** kalibracja kompasu i IMU, fuzja (Madgwick lub Mahony).
4. **Połączyć wszystko:** audio, IMU i kompas jednocześnie na wspólnej osi czasu, 30 minut bez zgubionych ramek,
   kierunek dźwięku w układzie świata.
5. **Model AI na UNO Q:** lokalna klasyfikacja dźwięku.
6. **Testy pod dronem:** docelowe zasilanie i montaż zamiast kartonu, sprawdzenie wpływu hałasu śmigieł.

## Zawartość repozytorium

- `firmware/` – projekt STM32CubeMX; własny kod jest w `firmware/App/`
- `tools/` – skrypty Pythona: odbiór, testy czujników, kalibracja, kierunek dźwięku
- `docs/` – wyniki etapów i schemat połączeń

Hashe commitów w `docs/` dotyczą wcześniejszego, lokalnego repozytorium.
