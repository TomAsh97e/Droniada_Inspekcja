/*
 * app.h — logika aplikacji, wywoływana z sekcji USER CODE w main.c.
 * Kod wygenerowany przez CubeMX zostaje nietknięty poza 3 wywołaniami.
 */
#ifndef APP_H
#define APP_H

#include <stdint.h>

void app_init(void);   /* main.c: USER CODE BEGIN 2 */
void app_loop(void);   /* main.c: USER CODE BEGIN 3 (w pętli while) */

/* usbd_cdc_if.c: CDC_Receive_FS — dane od PC, kontekst PRZERWANIA USB */
void app_cdc_rx(const uint8_t *buf, uint32_t len);

#endif /* APP_H */
