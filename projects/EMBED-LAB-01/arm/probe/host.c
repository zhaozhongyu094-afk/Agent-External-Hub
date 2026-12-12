/* Register substitutions for the unmodified public UART loop. */
#include <stdio.h>
#include <stdlib.h>
#include "stm32f4xx.h"

Port port;
Power power;
Flash flash;

Clock *clock_regs(void)
{
    static Clock r;
    r.CR |= (r.CR & ((1u << 16) | (1u << 24))) << 1;
    r.CFGR |= (r.CFGR & 3u) << 2;
    return &r;
}

Serial *serial_regs(void)
{
    static Serial tx = {.DR = UINT32_MAX};
    static unsigned count, busy, waits;
    if (tx.DR != UINT32_MAX) {
        if ((tx.CR1 & 0x2008u) != 0x2008u || !tx.BRR || busy) exit(2);
        /* Immediate mock, or one 8N1 frame simulated in 42 MHz bus cycles.
           Each SR read advances the virtual line by a single cycle. */
        busy = LINE_MODEL ? 10u * tx.BRR : 1u;
        tx.SR &= ~(1u << 6);
    }
    if (busy) {
        static uint32_t byte;
        if (tx.DR != UINT32_MAX) { byte = tx.DR; tx.DR = UINT32_MAX; }
        waits++;
        if (--busy == 0) {
            tx.SR |= 1u << 6;
            printf("%02x", (unsigned)byte);
            if (++count == 23) {
                printf(" %u %u\n", (unsigned)tx.BRR, waits);
                exit(0);
            }
        }
    }
    return &tx;
}
