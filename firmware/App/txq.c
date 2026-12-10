/*
 * txq.c — kolejka nadawcza USB CDC.
 * Fragment przekazany do CDC_Transmit_FS musi pozostać nietknięty aż do końca
 * transmisji, dlatego zwalniamy go dopiero, gdy CDC przestanie być zajęte.
 */
#include "txq.h"
#include "usbd_def.h"
#include "usbd_cdc.h"
#include "usbd_cdc_if.h"

#include <string.h>

#define TXQ_MAX_CHUNK  4096u

extern USBD_HandleTypeDef hUsbDeviceFS;

static uint8_t  q[TXQ_SIZE] __attribute__((aligned(4)));
static uint32_t head, tail;        /* liczniki rosnące; dane w [tail, head) */
static uint32_t inflight;          /* bajty od tail, które właśnie wysyła USB */
static uint32_t dropped;

static int cdc_busy(void)
{
    USBD_CDC_HandleTypeDef *h = (USBD_CDC_HandleTypeDef *)hUsbDeviceFS.pClassData;
    return (hUsbDeviceFS.dev_state != USBD_STATE_CONFIGURED) || (h == NULL) || (h->TxState != 0u);
}

int txq_push(const uint8_t *data, uint32_t len)
{
    if (TXQ_SIZE - (head - tail) < len) {
        dropped++;
        return -1;
    }
    uint32_t off = head % TXQ_SIZE;
    uint32_t first = TXQ_SIZE - off;
    if (first > len) {
        first = len;
    }
    memcpy(&q[off], data, first);
    memcpy(&q[0], data + first, len - first);    /* zawinięcie bufora */
    head += len;
    return 0;
}

void txq_service(void)
{
    if (cdc_busy()) {
        return;
    }
    tail += inflight;              /* poprzednia porcja wysłana */
    inflight = 0;

    uint32_t avail = head - tail;
    if (avail == 0u) {
        return;
    }
    uint32_t off = tail % TXQ_SIZE;
    uint32_t chunk = TXQ_SIZE - off;              /* do końca bufora, bez zawijania */
    if (chunk > avail) chunk = avail;
    if (chunk > TXQ_MAX_CHUNK) chunk = TXQ_MAX_CHUNK;

    if (CDC_Transmit_FS(&q[off], (uint16_t)chunk) == USBD_OK) {
        inflight = chunk;
    }
}

uint32_t txq_used(void)
{
    return head - tail;
}

uint32_t txq_dropped(void)
{
    return dropped;
}
