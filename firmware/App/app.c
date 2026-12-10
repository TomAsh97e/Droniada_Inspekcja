/*
 * app.c — logika aplikacji.
 *
 * Etap 0: USB CDC (status tekstowy, test przepustowości); dioda PE3 usunięta w etapie 6
 *         (PE3 = SAI1_SD_B).
 * Etap 1: skan I2C1, MPU6050 200 Hz, ramki IMU.
 * Etap 2a: rozpoznanie kompasu (adres + ID) w linii statusu.
 * Etap 2b: QMC5883L 100 Hz, ramki MAG (w trybie 'i' razem z IMU).
 * Etap 4: mikrofony INMP441 na SAI1 A (16 kHz, 2 sloty), ramki AUDIO w trybie 'a'.
 * Etap 5: mikrofon 2 w slocie 1 bloku A (WS przez negator 74HC04).
 * Etap 6: SAI1 B (PE3) — mikrofony 3 i 4, ramka AUDIO ma 4 kanały.
 *
 * Tryby (znak wysłany z PC):
 *   't' — tekst (domyślny): co 1 s linia statusu
 *   'b' — test przepustowości: ciągłe ramki FRAME_TYPE_TEST (etap 0)
 *   'i' — strumień czujników: ramki FRAME_TYPE_IMU (200 Hz) i FRAME_TYPE_MAG (100 Hz)
 *   'a' — strumień audio: ramki FRAME_TYPE_AUDIO (62,5 ramki/s po 256 próbek)
 *   's' — ponowny skan I2C i inicjalizacja czujników (bez odłączania USB)
 *   "DFU" — przejście do bootloadera USB DFU (wgrywanie bez B0 + NR)
 */
#include "app.h"
#include "boot.h"
#include "frame.h"
#include "imu.h"
#include "mag.h"
#include "i2c_bus.h"
#include "txq.h"
#include "audio.h"
#include "main.h"          /* HAL */
#include "i2c.h"
#include "tim.h"
#include "usbd_def.h"
#include "usbd_cdc.h"
#include "usbd_cdc_if.h"

#include <stdio.h>
#include <string.h>

extern USBD_HandleTypeDef hUsbDeviceFS;   /* zdefiniowany w usb_device.c */

#define STATUS_PERIOD_MS     1000u
#define TEST_WORDS           512u     /* 512 × uint32 = 2048 B danych w ramce */
#define TEST_PAYLOAD_LEN     (TEST_WORDS * 4u)
#define TEST_FRAME_LEN       (FRAME_OVERHEAD + TEST_PAYLOAD_LEN)   /* 2060 B */
#define IMU_PAYLOAD_LEN      18u      /* t_us (u32) + 7 × int16 */
#define MAG_PAYLOAD_LEN      12u      /* t_us (u32) + 3 × int16 + status + rezerwa */
#define I2C_SCAN_MAX         8u
#define RESCAN_PERIOD_MS     2000u    /* automatyczny skan, gdy MPU6050 nie odpowiada */
#define AUDIO_HDR_LEN        12u      /* first_sample, t_us, frames, slots, bits */
#define AUDIO_PAYLOAD_LEN    (AUDIO_HDR_LEN + AUDIO_HALF_FRAMES * AUDIO_CHANNELS * 4u)   /* 4108 B */

typedef enum { MODE_TEXT = 0, MODE_STREAM, MODE_IMU, MODE_AUDIO } app_mode_t;

static app_mode_t g_mode = MODE_TEXT;
static volatile uint8_t g_cmd;           /* komenda z przerwania USB, 0 = brak */

/* --- etap 0: test przepustowości (dwa bufory na zmianę, poza kolejką) --- */
static uint8_t  tx_buf[2][TEST_FRAME_LEN] __attribute__((aligned(4)));
static uint8_t  tx_idx;
static uint8_t  tx_ready;
static uint32_t frame_seq;
static uint32_t word_counter;

/* --- etap 1: wynik skanu I2C --- */
static uint8_t  i2c_found[I2C_SCAN_MAX];
static uint8_t  i2c_found_n;

/* --- etap 4: audio --- */
static uint8_t  audio_frame[FRAME_OVERHEAD + AUDIO_PAYLOAD_LEN] __attribute__((aligned(4)));
static uint32_t audio_peak[AUDIO_CHANNELS];   /* szczyt |próbka| od ostatniej linii statusu */
static uint32_t audio_tx_drop;             /* ramki audio odrzucone (pełna kolejka USB) */

static char     status_line[768];
static uint32_t status_t, rescan_t;
static uint32_t scan_count;

static int usb_configured(void)
{
    return hUsbDeviceFS.dev_state == USBD_STATE_CONFIGURED;
}

static const char *rev_name(uint32_t rev)
{
    switch (rev) {
    case 0x1003u: return "Y";
    case 0x2003u: return "V";
    default:      return "?";
    }
}

static const char *imu_result_name(imu_result_t r)
{
    switch (r) {
    case IMU_OK:           return "ok";
    case IMU_ERR_NOACK:    return "noack";
    case IMU_ERR_WHOAMI:   return "whoami";
    case IMU_ERR_CONFIG:   return "config";
    default:               return "none";
    }
}

/* Skan adresów 7-bitowych 0x08..0x77 (pozostałe są zarezerwowane) */
static void i2c_scan(void)
{
    i2c_found_n = 0;
    for (uint8_t a = 0x08u; a <= 0x77u; a++) {
        if (HAL_I2C_IsDeviceReady(&hi2c1, (uint16_t)(a << 1), 1, 2) == HAL_OK &&
            i2c_found_n < I2C_SCAN_MAX) {
            i2c_found[i2c_found_n++] = a;
        }
    }
}

static void send_status(uint32_t now)
{
    const imu_status_t *imu = imu_status();
    uint32_t rev = HAL_GetREVID();   /* DBGMCU_IDCODE[31:16] */
    uint32_t dev = HAL_GetDEVID();   /* DBGMCU_IDCODE[11:0], H743 = 0x450 */
    char scan[I2C_SCAN_MAX * 3 + 1] = "";
    char mag_id[8] = "";
    int pos = 0;
    const mag_info_t *mag = mag_info();
    const i2c_bus_status_t *bus = i2c_bus_status();
    const audio_status_t *au = audio_status();
    const volatile boot_trace_t *bt = boot_trace();

    for (uint8_t i = 0; i < mag->id_len; i++) {
        snprintf(&mag_id[2 * i], 3, "%02X", mag->id[i]);
    }

    for (uint8_t i = 0; i < i2c_found_n; i++) {
        pos += snprintf(&scan[pos], sizeof scan - (size_t)pos, i ? ",%02X" : "%02X",
                        i2c_found[i]);
    }

    int n = snprintf(status_line, sizeof status_line,
                     "t=%lu ms dev=0x%03lX rev=0x%04lX(%s) SYSCLK=%lu HCLK=%lu "
                     "PCLK1=%lu cnt=%lu i2c=[%s] who=0x%02X imu=%s imu_n=%lu "
                     "ovr=%lu drop=%lu i2c_err=%lu i2c_ec=0x%lX rec=%lu txq_drop=%lu "
                     "mag=%s mag_addr=0x%02X mag_id=%s mag_init=%s mag_n=%lu mag_ovl=%lu "
                     "mag_dor=%lu mag_drop=%lu scl=%d sda=%d scans=%lu "
                     "sai=%s sai_ker=%lu mckdiv=%lu a_blk=%lu a_ovr=%lu sai_err=%lu "
                     "sai_ec=0x%lX a_drop=%lu a_pk0=%lu a_pk1=%lu a_pk2=%lu a_pk3=%lu "
                     "ab_skew=%ld ab_skew_max=%lu sai_start=0x%lX b_fserr=%lu "
                     "boots=%lu dfu_req=%lu bt=[%08lX/%08lX/%08lX,%08lX/%08lX/%08lX,"
                     "%08lX/%08lX/%08lX,%08lX/%08lX/%08lX]\r\n",
                     (unsigned long)now, (unsigned long)dev, (unsigned long)rev,
                     rev_name(rev),
                     (unsigned long)HAL_RCC_GetSysClockFreq(),
                     (unsigned long)HAL_RCC_GetHCLKFreq(),
                     (unsigned long)HAL_RCC_GetPCLK1Freq(),
                     (unsigned long)word_counter,
                     scan, imu->who_am_i, imu_result_name(imu->result),
                     (unsigned long)imu->irq_count, (unsigned long)imu->overruns,
                     (unsigned long)imu->dropped, (unsigned long)bus->errors,
                     (unsigned long)bus->last_err_code, (unsigned long)bus->recoveries,
                     (unsigned long)txq_dropped(),
                     mag_type_name(mag->type), mag->addr, mag_id[0] ? mag_id : "-",
                     mag_init_name(mag->init), (unsigned long)mag->count,
                     (unsigned long)mag->overflows, (unsigned long)mag->skipped,
                     (unsigned long)mag->dropped,
                     /* stan pinów (IDR działa też w trybie AF): wolna magistrala = 1 1 */
                     (GPIOB->IDR & GPIO_PIN_8) ? 1 : 0, (GPIOB->IDR & GPIO_PIN_9) ? 1 : 0,
                     (unsigned long)scan_count,
                     au->running ? "ok" : (au->start_result ? "err" : "off"),
                     (unsigned long)audio_kernel_hz(), (unsigned long)audio_mckdiv(),
                     (unsigned long)au->blocks, (unsigned long)au->overruns,
                     (unsigned long)au->sai_errors, (unsigned long)au->last_err_code,
                     (unsigned long)audio_tx_drop,
                     (unsigned long)audio_peak[0], (unsigned long)audio_peak[1],
                     (unsigned long)audio_peak[2], (unsigned long)audio_peak[3],
                     (long)au->ab_skew, (unsigned long)au->ab_skew_max,
                     (unsigned long)au->start_result,
                     (unsigned long)au->b_fs_err,
                     (unsigned long)bt->count, (unsigned long)bt->requests,
                     (unsigned long)bt->h[0].magic, (unsigned long)bt->h[0].vtor, (unsigned long)bt->h[0].rsr,
                     (unsigned long)bt->h[1].magic, (unsigned long)bt->h[1].vtor, (unsigned long)bt->h[1].rsr,
                     (unsigned long)bt->h[2].magic, (unsigned long)bt->h[2].vtor, (unsigned long)bt->h[2].rsr,
                     (unsigned long)bt->h[3].magic, (unsigned long)bt->h[3].vtor, (unsigned long)bt->h[3].rsr);
    memset(audio_peak, 0, sizeof audio_peak);
    if (n > 0 && txq_used() == 0u) {   /* gdy PC nie czyta, nie gromadzimy starych linii */
        txq_push((const uint8_t *)status_line, (uint32_t)n);
    }
}

/* Ramka testowa: słowo 0 = czas MCU w ms, słowa 1..511 = kolejne wartości licznika */
static void build_test_frame(uint8_t *buf, uint32_t now)
{
    uint32_t *w = (uint32_t *)FRAME_PAYLOAD(buf);   /* offset 10: dostęp niewyrównany,
                                                      Cortex-M7 to obsługuje */
    w[0] = now;
    for (uint32_t i = 1; i < TEST_WORDS; i++) {
        w[i] = word_counter++;
    }
    frame_finalize(buf, FRAME_TYPE_TEST, frame_seq++, (uint16_t)TEST_PAYLOAD_LEN);
}

/* Ramka IMU: t_us, ax, ay, az, temp, gx, gy, gz (int16 little-endian, surowe LSB) */
static void send_imu_frame(const imu_sample_t *s)
{
    uint8_t f[FRAME_OVERHEAD + IMU_PAYLOAD_LEN];
    uint8_t *p = FRAME_PAYLOAD(f);

    memcpy(p, &s->t_us, 4);
    for (uint32_t i = 0; i < 7u; i++) {          /* big-endian z MPU -> little-endian */
        p[4 + 2 * i]     = s->raw[2 * i + 1];
        p[4 + 2 * i + 1] = s->raw[2 * i];
    }
    uint32_t len = frame_finalize(f, FRAME_TYPE_IMU, s->n, IMU_PAYLOAD_LEN);
    txq_push(f, len);
}

/* Ramka MAG: t_us, mx, my, mz (int16 little-endian, surowe LSB), status, 0 */
static void send_mag_frame(const mag_sample_t *m)
{
    uint8_t f[FRAME_OVERHEAD + MAG_PAYLOAD_LEN];
    uint8_t *p = FRAME_PAYLOAD(f);

    memcpy(p, &m->t_us, 4);
    memcpy(p + 4, &m->x, 2);
    memcpy(p + 6, &m->y, 2);
    memcpy(p + 8, &m->z, 2);
    p[10] = m->status;
    p[11] = 0;
    uint32_t len = frame_finalize(f, FRAME_TYPE_MAG, m->n, MAG_PAYLOAD_LEN);
    txq_push(f, len);
}

/* Jeden gotowy blok audio z obu bloków SAI: rozszerzenie znaku 24 -> 32 bity,
   przeplot 4 kanałów (mik. 1, 2 = blok A slot 0, 1; mik. 3, 4 = blok B slot 0, 1),
   szczyty do statusu, w trybie 'a' ramka do kolejki USB. Zwraca 1, gdy był blok. */
static int audio_service(void)
{
    const int32_t *da, *db;
    uint32_t first, t_us;

    if (!audio_get(&da, &db, &first, &t_us)) {
        return 0;
    }
    uint8_t *p = FRAME_PAYLOAD(audio_frame);
    uint16_t frames = (uint16_t)AUDIO_HALF_FRAMES;
    memcpy(p, &first, 4);
    memcpy(p + 4, &t_us, 4);
    memcpy(p + 8, &frames, 2);
    p[10] = (uint8_t)AUDIO_CHANNELS;
    p[11] = 24u;
    uint8_t *out = p + AUDIO_HDR_LEN;
    for (uint32_t j = 0; j < AUDIO_HALF_FRAMES; j++) {
        const int32_t src[AUDIO_CHANNELS] = { da[2u * j], da[2u * j + 1u],
                                              db[2u * j], db[2u * j + 1u] };
        for (uint32_t c = 0; c < AUDIO_CHANNELS; c++) {
            int32_t v = (int32_t)((uint32_t)src[c] << 8) >> 8;   /* bity 23..0, znak z bitu 23 */
            uint32_t a = (uint32_t)(v < 0 ? -v : v);
            if (a > audio_peak[c]) {
                audio_peak[c] = a;
            }
            memcpy(out, &v, 4);
            out += 4;
        }
    }
    audio_release();

    if (g_mode == MODE_AUDIO && usb_configured()) {
        uint32_t len = frame_finalize(audio_frame, FRAME_TYPE_AUDIO, first / AUDIO_HALF_FRAMES,
                                      (uint16_t)AUDIO_PAYLOAD_LEN);
        if (txq_push(audio_frame, len) != 0) {
            audio_tx_drop++;
        }
    }
    return 1;
}

/* Skan magistrali i inicjalizacja czujników (blokująco, łańcuch przerwań wyłączony) */
static void sensors_setup(void)
{
    i2c_scan();
    mag_identify(i2c_found, i2c_found_n);
    imu_init();
    mag_init();
    i2c_bus_start();                        /* od teraz odczyty w przerwaniach */
    scan_count++;
}

void app_init(void)
{
    crc16_init();
    HAL_TIM_Base_Start(&htim2);      /* TIM2: 1 MHz, 32 bity — znaczniki czasu */
    sensors_setup();
    audio_start();                   /* SAI1 B i A + DMA kołowe, działa bez przerwy */
    status_t = rescan_t = HAL_GetTick();
}

void app_cdc_rx(const uint8_t *buf, uint32_t len)
{
    /* Kontekst przerwania: tylko zapamiętujemy komendę */
    static const char dfu_seq[] = "DFU";
    static uint8_t dfu_pos;

    for (uint32_t i = 0; i < len; i++) {
        uint8_t c = buf[i];
        if (c == 'b' || c == 't' || c == 'i' || c == 's' || c == 'a') {
            g_cmd = c;
        }
        dfu_pos = (c == (uint8_t)dfu_seq[dfu_pos]) ? (uint8_t)(dfu_pos + 1u)
                                                   : (uint8_t)(c == 'D');
        if (dfu_pos == 3u) {
            dfu_pos = 0;
            g_cmd = 'D';
        }
    }
}

void app_loop(void)
{
    uint32_t now = HAL_GetTick();
    imu_sample_t s;

    /* 1. (dioda PE3 usunięta w etapie 6 — pin jest teraz linią SD_B mikrofonów 3/4) */

    /* 2. Komendy z PC */
    uint8_t cmd = g_cmd;
    if (cmd != 0u) {
        g_cmd = 0;
        if (cmd == 'D') {
            HAL_Delay(20);                /* niech USB skończy odbiór */
            boot_request_dfu();           /* nie wraca */
        } else if (cmd == 'b') {                 /* start testu od zera */
            g_mode = MODE_STREAM;
            frame_seq = 0;
            word_counter = 0;
            tx_ready = 0;
        } else if (cmd == 's') {
            i2c_bus_stop();
            sensors_setup();
            rescan_t = now;
        } else if (cmd == 'i') {
            mag_sample_t m;
            while (imu_pop(&s)) { }       /* wyrzuć stare próbki */
            while (mag_pop(&m)) { }
            g_mode = MODE_IMU;
        } else if (cmd == 'a') {
            g_mode = MODE_AUDIO;
        } else {
            g_mode = MODE_TEXT;
        }
    }

    /* 3. Próbki IMU: zawsze odbieramy (licznik w statusie), wysyłamy w trybie 'i' */
    i2c_bus_service();                    /* odblokowanie magistrali po błędzie */
    if (imu_status()->result != IMU_OK && now - rescan_t >= RESCAN_PERIOD_MS) {
        rescan_t = now;                   /* np. przewód był odpięty przy starcie */
        i2c_bus_stop();
        sensors_setup();
    }
    while (imu_pop(&s)) {
        if (g_mode == MODE_IMU && usb_configured()) {
            send_imu_frame(&s);
        }
    }
    for (int k = 0; k < (int)AUDIO_RING_BLOCKS && audio_service(); k++) { }   /* etap 4: wszystkie gotowe bloki */
    mag_sample_t m;
    while (mag_pop(&m)) {
        if (g_mode == MODE_IMU && usb_configured()) {
            send_mag_frame(&m);
        }
    }

    if (!usb_configured()) {
        return;
    }

    /* 4. Wysyłanie */
    if (g_mode == MODE_STREAM) {
        /* Test przepustowości z etapu 0 — bez zmian, z pominięciem kolejki */
        if (!tx_ready) {
            build_test_frame(tx_buf[tx_idx], now);
            tx_ready = 1;
        }
        if (CDC_Transmit_FS(tx_buf[tx_idx], (uint16_t)TEST_FRAME_LEN) == USBD_OK) {
            tx_idx ^= 1u;
            tx_ready = 0;
        }
        return;
    }

    if (g_mode == MODE_TEXT && now - status_t >= STATUS_PERIOD_MS) {
        status_t = now;
        send_status(now);
    }
    txq_service();
}
