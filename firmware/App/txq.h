/*
 * txq.h — kolejka nadawcza USB CDC (bufor kołowy).
 * Ramki z różnych czujników są dokładane do kolejki, a pętla główna
 * wysyła je w możliwie dużych porcjach. Używać tylko z pętli głównej.
 */
#ifndef TXQ_H
#define TXQ_H

#include <stdint.h>

#define TXQ_SIZE   32768u   /* ~7 ramek audio 4-kanałowych (112 ms) zapasu na opóźnienia PC */

int      txq_push(const uint8_t *data, uint32_t len);  /* 0 = OK, -1 = brak miejsca */
void     txq_service(void);                            /* wywoływać w każdym obiegu pętli */
uint32_t txq_used(void);
uint32_t txq_dropped(void);                            /* odrzucone ramki */

#endif /* TXQ_H */
