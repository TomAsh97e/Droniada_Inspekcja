/*
 * audio.c — odbiór z SAI1 blok A i B przez dwa DMA kołowe do pierścieni bloków.
 *
 * Bufory DMA leżą pod stałymi adresami w D2 SRAM1 (0x30000000, 128 KB):
 *  - DMA1 nie ma dostępu do DTCM (tam linker kładzie zmienne),
 *  - region "RAM_D2" w skrypcie linkera jest pusty, więc nic go nie nadpisze,
 *  - D-cache jest włączony, więc przed odczytem bloku unieważniamy jego linie
 *    (SCB_InvalidateDCache_by_Addr) — CPU czyta wtedy z RAM to, co zapisało DMA.
 *    Blok = 2048 B, wyrównany do 32 B.
 *   A: 0x30000000 .. 0x30007FFF, B: 0x30008000 .. 0x3000FFFF.
 *
 * Blok B jest synchronicznym slave'em bloku A (wspólne SCK i WS), a jego DMA
 * startuje przed A — oba zapisują więc te same ramki I2S, a pozycje zapisu
 * różnią się najwyżej o słowo w trakcie transferu (mierzone: ab_skew).
 *
 * Pozycję zapisu bierzemy z licznika DMA bloku A (NDTR) + liczby obiegów
 * (przerwanie TC), z zapasem AUDIO_GUARD_WORDS na spóźnione DMA bloku B.
 * Czas: SAI i TIM2 pochodzą z tego samego kwarcu (zmierzone 0 ppm), więc koniec
 * bloku b = czas ostatniego przerwania HT/TC + (b - blok_przerwania) × 16 ms.
 */
#include "audio.h"
#include "main.h"
#include "sai.h"
#include "tim.h"

#include <string.h>

#define AUDIO_BUF_A_ADDR  0x30000000u                              /* D2 SRAM1 */
#define AUDIO_BUF_B_ADDR  0x30008000u
#define AUDIO_BUF_WORDS   (AUDIO_RING_BLOCKS * AUDIO_HALF_WORDS)    /* 8192 słów = 32 KB */
#define AUDIO_BUF_BYTES   (AUDIO_BUF_WORDS * 4u)
#define AUDIO_GUARD_WORDS 4u          /* 2 ramki = 125 us zapasu na DMA bloku B */
#define BLOCK_US          (AUDIO_HALF_FRAMES * 1000000u / AUDIO_FS_HZ)  /* 16000 us */

static int32_t *const buf_a = (int32_t *)AUDIO_BUF_A_ADDR;
static int32_t *const buf_b = (int32_t *)AUDIO_BUF_B_ADDR;

static audio_status_t st;
static volatile uint32_t wraps;          /* pełne obiegi pierścienia A (przerwanie TC) */
static volatile uint32_t anchor_block;   /* koniec bloku (numer) przy ostatnim HT/TC */
static volatile uint32_t anchor_t_us;    /* TIM2 przy ostatnim HT/TC */
static uint64_t last_wr;                 /* ostatnia pozycja zapisu A (słowa od startu) */
static uint32_t rd_block;                /* następny blok do odebrania */

void audio_start(void)
{
    /* Zegary pamięci D2 SRAM1..3 (bez nich zapis DMA może nie dotrzeć) */
    __HAL_RCC_D2SRAM1_CLK_ENABLE();
    __HAL_RCC_D2SRAM2_CLK_ENABLE();
    __HAL_RCC_D2SRAM3_CLK_ENABLE();

    memset(buf_a, 0, AUDIO_BUF_BYTES);
    memset(buf_b, 0, AUDIO_BUF_BYTES);
    /* zapis zer do RAM i usunięcie linii z cache, zanim DMA zacznie pisać */
    SCB_CleanInvalidateDCache_by_Addr((void *)buf_a, (int32_t)AUDIO_BUF_BYTES);
    SCB_CleanInvalidateDCache_by_Addr((void *)buf_b, (int32_t)AUDIO_BUF_BYTES);
    wraps = 0;
    last_wr = 0;
    rd_block = 0;
    st.blocks = 0;
    st.ab_skew = 0;
    st.ab_skew_max = 0;
    st.b_fs_err = 0;
    anchor_block = 0;
    anchor_t_us = TIM2->CNT;

    /* Najpierw slave (B): włączony czeka na zegary z A, więc złapie pierwszą ramkę */
    uint32_t rb = (uint32_t)HAL_SAI_Receive_DMA(&hsai_BlockB1, (uint8_t *)buf_b,
                                                (uint16_t)AUDIO_BUF_WORDS);
    /* HAL w trybie slave włącza przerwania AFSDET/LFSDET (za wczesny / spóźniony WS)
       i przy takim zdarzeniu przerywa DMA. Start zegarów bloku A potrafi je wywołać
       raz, a sprzęt i tak synchronizuje się na następnej ramce — więc tylko liczymy
       (audio_get odczytuje flagi), bez zatrzymywania odbioru. Zegarów jeszcze nie ma,
       więc nic nie zdąży się zgłosić przed wyłączeniem. */
    __HAL_SAI_DISABLE_IT(&hsai_BlockB1, SAI_IT_AFSDET | SAI_IT_LFSDET);
    uint32_t ra = (uint32_t)HAL_SAI_Receive_DMA(&hsai_BlockA1, (uint8_t *)buf_a,
                                                (uint16_t)AUDIO_BUF_WORDS);
    st.start_result = ra | (rb << 8);
    st.running = (st.start_result == 0u);
}

void audio_stop(void)
{
    /* (czeka z timeoutem na SysTick — wołać przy włączonych przerwaniach) */
    HAL_SAI_DMAStop(&hsai_BlockA1);
    HAL_SAI_DMAStop(&hsai_BlockB1);
    HAL_SAI_DeInit(&hsai_BlockA1);
    HAL_SAI_DeInit(&hsai_BlockB1);
    st.running = 0;
}

/* Pozycja zapisu DMA bloku A w słowach od startu (kontekst pętli głównej);
   przy okazji różnica pozycji B − A. */
static uint64_t write_pos(void)
{
    uint32_t w1, w2, ndtr_a, ndtr_b;
    do {
        w1 = wraps;
        ndtr_a = __HAL_DMA_GET_COUNTER(hsai_BlockA1.hdmarx);
        ndtr_b = __HAL_DMA_GET_COUNTER(hsai_BlockB1.hdmarx);
        w2 = wraps;
    } while (w1 != w2);

    /* B zapisało (BUF − ndtr_b) słów obiegu, A (BUF − ndtr_a): B − A = ndtr_a − ndtr_b */
    int32_t skew = (int32_t)ndtr_a - (int32_t)ndtr_b;
    if (skew > (int32_t)(AUDIO_BUF_WORDS / 2u)) {
        skew -= (int32_t)AUDIO_BUF_WORDS;           /* jedno z DMA właśnie zawinęło */
    } else if (skew < -(int32_t)(AUDIO_BUF_WORDS / 2u)) {
        skew += (int32_t)AUDIO_BUF_WORDS;
    }
    st.ab_skew = skew;

    uint32_t fs = hsai_BlockB1.Instance->SR & (SAI_xSR_AFSDET | SAI_xSR_LFSDET);
    if (fs != 0u) {                    /* zdarzenie synchronizacji WS w bloku B */
        st.b_fs_err++;
        hsai_BlockB1.Instance->CLRFR = fs;
    }
    uint32_t mag = (uint32_t)(skew < 0 ? -skew : skew);
    if (mag > st.ab_skew_max) {
        st.ab_skew_max = mag;
    }

    uint64_t pos = (uint64_t)w1 * AUDIO_BUF_WORDS + (AUDIO_BUF_WORDS - ndtr_a);
    if (pos < last_wr) {
        pos += AUDIO_BUF_WORDS;        /* DMA już zawinęło, przerwanie TC jeszcze nie */
    }
    last_wr = pos;
    return pos;
}

int audio_get(const int32_t **a, const int32_t **b, uint32_t *first_sample, uint32_t *t_us)
{
    if (!st.running) {
        return 0;
    }
    uint64_t pos = write_pos();
    pos = (pos > AUDIO_GUARD_WORDS) ? pos - AUDIO_GUARD_WORDS : 0u;
    uint32_t wr_block = (uint32_t)(pos / AUDIO_HALF_WORDS);   /* bloki pełne w A i B */
    st.blocks = wr_block;
    if (rd_block >= wr_block) {
        return 0;
    }
    /* DMA pisze teraz blok wr_block; bezpiecznie czytamy najwyżej RING-2 bloki wstecz */
    if (wr_block - rd_block > AUDIO_RING_BLOCKS - 2u) {
        uint32_t skip = wr_block - rd_block - (AUDIO_RING_BLOCKS - 2u);
        st.overruns += skip;
        rd_block += skip;
    }
    uint32_t off = (rd_block % AUDIO_RING_BLOCKS) * AUDIO_HALF_WORDS;
    SCB_InvalidateDCache_by_Addr((void *)(buf_a + off), (int32_t)(AUDIO_HALF_WORDS * 4u));
    SCB_InvalidateDCache_by_Addr((void *)(buf_b + off), (int32_t)(AUDIO_HALF_WORDS * 4u));

    uint32_t primask = __get_PRIMASK();
    __disable_irq();                   /* spójna para (blok, czas) z przerwania */
    uint32_t ab = anchor_block, at = anchor_t_us;
    __set_PRIMASK(primask);

    *a = buf_a + off;
    *b = buf_b + off;
    *first_sample = rd_block * AUDIO_HALF_FRAMES;
    *t_us = at + (uint32_t)((int32_t)(rd_block + 1u - ab) * (int32_t)BLOCK_US);
    return 1;
}

void audio_release(void)
{
    rd_block++;
}

const audio_status_t *audio_status(void)
{
    return &st;
}

uint32_t audio_kernel_hz(void)
{
    return HAL_RCCEx_GetPeriphCLKFreq(RCC_PERIPHCLK_SAI1);
}

uint32_t audio_mckdiv(void)
{
    return hsai_BlockA1.Init.Mckdiv;   /* HAL liczy go z zegara i AudioFrequency */
}

/* --- przerwania DMA (kontekst przerwania), co 8 bloków = 128 ms ---
   Czas i obiegi liczymy tylko z bloku A; przerwania bloku B nic nie robią. */

void HAL_SAI_RxHalfCpltCallback(SAI_HandleTypeDef *hsai)
{
    if (hsai == &hsai_BlockA1) {
        anchor_t_us = TIM2->CNT;
        anchor_block = wraps * AUDIO_RING_BLOCKS + AUDIO_RING_BLOCKS / 2u;
    }
}

void HAL_SAI_RxCpltCallback(SAI_HandleTypeDef *hsai)
{
    if (hsai == &hsai_BlockA1) {
        anchor_t_us = TIM2->CNT;
        wraps++;
        anchor_block = wraps * AUDIO_RING_BLOCKS;
    }
}

void HAL_SAI_ErrorCallback(SAI_HandleTypeDef *hsai)
{
    if (hsai == &hsai_BlockA1) {
        st.sai_errors++;
        st.last_err_code = hsai->ErrorCode;
    } else if (hsai == &hsai_BlockB1) {
        st.sai_errors++;
        st.last_err_code = hsai->ErrorCode | 0x80000000u;
    }
}
