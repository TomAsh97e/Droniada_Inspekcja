/*
 * audio.h — mikrofony INMP441 na SAI1 (I2S Standard, 24 bity w slocie 32-bitowym,
 * 2 sloty na blok, 16 kHz). L/R wszystkich modułów = GND (na stałe na płytce).
 *   blok A (Master RX, PE6 = SD_A): slot 0 = mikrofon 1 (WS wprost z PE4),
 *                                   slot 1 = mikrofon 2 (WS przez negator 74HC04)
 *   blok B (synchroniczny Slave RX, PE3 = SD_B; SCK i WS wewnętrznie z bloku A):
 *                                   slot 0 = mikrofon 3 (WS wprost z PE4),
 *                                   slot 1 = mikrofon 4 (WS przez negator)
 * Kanały na zewnątrz: 0..3 = mikrofony 1..4.
 * Każdy blok ma własne DMA kołowe do D2 SRAM1 (pierścień 16 bloków po 256 ramek
 * = 256 ms), więc pętla główna może się zatrzymać (np. ponowna inicjalizacja I2C,
 * ~110 ms) bez utraty dźwięku. D-cache unieważniany przed odczytem bloku.
 * Blok B startuje przed A, więc oba zaczynają od tej samej ramki I2S.
 * Numer próbki audio (licznik ramek I2S od startu DMA) to wspólna oś czasu projektu.
 */
#ifndef AUDIO_H
#define AUDIO_H

#include <stdint.h>

#define AUDIO_FS_HZ         16000u
#define AUDIO_SLOTS         2u        /* slotów w jednym bloku SAI */
#define AUDIO_CHANNELS      4u        /* blok A (2) + blok B (2) */
#define AUDIO_HALF_FRAMES   256u      /* ramek w bloku = 16 ms przy 16 kHz */
#define AUDIO_HALF_WORDS    (AUDIO_HALF_FRAMES * AUDIO_SLOTS)
#define AUDIO_RING_BLOCKS   16u       /* 256 ms zapasu */

typedef struct {
    uint8_t  running;
    uint32_t blocks;                  /* bloki zapisane przez DMA od startu */
    uint32_t overruns;                /* bloki nadpisane, zanim pętla główna je odebrała */
    volatile uint32_t sai_errors;     /* błędy z obu bloków */
    volatile uint32_t last_err_code;  /* hsai.ErrorCode; bit 31 = 1, gdy z bloku B */
    uint32_t start_result;            /* HAL_StatusTypeDef: bity 0..7 blok A, 8..15 blok B */
    int32_t  ab_skew;                 /* pozycja zapisu B − A [słowa], ostatni pomiar */
    uint32_t ab_skew_max;             /* największe |B − A| od startu [słowa] */
    uint32_t b_fs_err;                /* zdarzenia AFSDET/LFSDET w bloku B (WS nie w porę) */
} audio_status_t;

void audio_start(void);
/* Najstarszy nieodebrany blok: *a i *b = po AUDIO_HALF_WORDS słów (przeplot slot0, slot1)
   z bloku A i B tej samej chwili, 24-bitowe próbki wyrównane do prawej
   (bez rozszerzenia znaku), *first_sample = numer pierwszej ramki,
   *t_us = TIM2 na końcu bloku. Po użyciu: audio_release(). Zwraca 0, gdy nie ma bloku. */
int  audio_get(const int32_t **a, const int32_t **b, uint32_t *first_sample, uint32_t *t_us);
void audio_release(void);
const audio_status_t *audio_status(void);
uint32_t audio_kernel_hz(void);
uint32_t audio_mckdiv(void);
void audio_stop(void);                /* przed skokiem do bootloadera */

#endif /* AUDIO_H */
