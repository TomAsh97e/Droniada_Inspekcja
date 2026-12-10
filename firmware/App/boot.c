/*
 * boot.c — przejście do bootloadera systemowego STM32H743 (USB DFU).
 *
 * Sposób: znacznik w nieużywanej pamięci AXI SRAM (region "RAM" w linkerze
 * jest pusty, a reset programowy nie kasuje SRAM) + NVIC_SystemReset().
 * Po resecie, zanim ruszy cokolwiek z HAL, boot_early_check() widzi znacznik
 * i skacze pod adres bootloadera (AN2606: 0x1FF09800 dla H74x/H75x).
 *
 * Dodatkowo: po wgraniu przez dfu-util z opcją ':leave' bootloader skacze do
 * programu bez resetu i zostawia SCB->VTOR wskazujący na siebie. Wtedy robimy
 * czysty reset, żeby program startował zawsze z tego samego stanu.
 */
#include "boot.h"
#include "main.h"
#include "audio.h"

#define BOOT_MAGIC        0xDF00B007u
#define SYSMEM_BOOT_ADDR  0x1FF09800u
#define APP_VTOR          0x08000000u

/* Diagnostyka startów: w AXI SRAM (reset jej nie kasuje), 4 ostatnie starty */
#define TRACE_ADDR   0x2407FF00u
#define TRACE_SIG    0xB0071234u
static volatile boot_trace_t *const trace = (volatile boot_trace_t *)TRACE_ADDR;

const volatile boot_trace_t *boot_trace(void)
{
    return trace;
}

void boot_early_check(void)
{
    /* Znacznik w rejestrze podtrzymywanym RTC_BKP0R: reset programowy go nie kasuje.
       (Słowo w AXI SRAM ginęło: ostatni zapis przed resetem nie docierał do pamięci.) */
    RCC->APB4ENR |= RCC_APB4ENR_RTCAPBEN;   /* dostęp do rejestrów RTC (odczyt) */
    __DSB();
    volatile uint32_t *magic = &RTC->BKP0R;

    if (trace->sig != TRACE_SIG) {
        for (uint32_t i = 0; i < sizeof(boot_trace_t) / 4u; i++) {
            ((volatile uint32_t *)TRACE_ADDR)[i] = 0;
        }
        trace->sig = TRACE_SIG;
    }
    trace->count++;
    for (int i = BOOT_TRACE_N - 1; i > 0; i--) {
        trace->h[i].magic = trace->h[i - 1].magic;
        trace->h[i].vtor  = trace->h[i - 1].vtor;
        trace->h[i].rsr   = trace->h[i - 1].rsr;
    }
    trace->h[0].magic = *magic;
    trace->h[0].vtor  = SCB->VTOR;
    trace->h[0].rsr   = RCC->RSR;
    RCC->RSR |= RCC_RSR_RMVF;               /* następny start pokaże tylko swoją przyczynę */

    if (*magic == BOOT_MAGIC) {
        PWR->CR1 |= PWR_CR1_DBP;            /* zapis do domeny podtrzymywanej */
        *magic = 0;                         /* jednorazowo: następny reset = normalny start */
        PWR->CR1 &= ~PWR_CR1_DBP;
        uint32_t sp = *(volatile uint32_t *)SYSMEM_BOOT_ADDR;
        uint32_t pc = *(volatile uint32_t *)(SYSMEM_BOOT_ADDR + 4u);
        __set_MSP(sp);
        ((void (*)(void))pc)();             /* nie wraca */
    }
    if (SCB->VTOR != APP_VTOR) {            /* start po skoku z bootloadera */
        NVIC_SystemReset();
    }
}

void boot_request_dfu(void)
{
    /* Przed resetem zatrzymujemy wszystko, co pisze do pamięci w tle (DMA SAI)
       i wyłączamy przerwania — reset ma zastać spokojny układ. */
    trace->requests++;
    audio_stop();                           /* SAI1 A i B (czeka na SysTick — przed __disable_irq) */
    __disable_irq();
    SCB_CleanDCache();                      /* dziennik startów do SRAM */
    __HAL_RCC_RTC_CLK_ENABLE();             /* zegar szyny APB rejestrów RTC */
    HAL_PWR_EnableBkUpAccess();
    RTC->BKP0R = BOOT_MAGIC;
    (void)RTC->BKP0R;                       /* odczyt: zapis na pewno dotarł */
    __DSB();
    NVIC_SystemReset();
}
