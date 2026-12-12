/* Just the registers used by the pinned USART2 example, not a vendor SDK. */
#ifndef BENCH_STM32F4XX_H
#define BENCH_STM32F4XX_H
#include <stdint.h>

typedef struct {
    volatile uint32_t CR, PLLCFGR, CFGR, CIR, pad0[8], AHB1ENR, pad1[3], APB1ENR;
} Clock;
typedef struct {
    volatile uint32_t MODER, OTYPER, OSPEEDR, PUPDR, IDR, ODR, BSRR, LCKR, AFR[2];
} Port;
typedef struct { volatile uint32_t SR, DR, BRR, CR1; } Serial;
typedef struct { volatile uint32_t CR; } Power;
typedef struct { volatile uint32_t ACR; } Flash;

#ifdef HOST_MOCK
extern Clock *clock_regs(void);
extern Serial *serial_regs(void);
extern Port port;
extern Power power;
extern Flash flash;
#define RCC clock_regs()
#define USART2 serial_regs()
#define GPIOA (&port)
#define PWR (&power)
#define FLASH (&flash)
#else
#define RCC ((Clock *)0x40023800u)
#define PWR ((Power *)0x40007000u)
#define FLASH ((Flash *)0x40023c00u)
#define GPIOA ((Port *)0x40020000u)
#define USART2 ((Serial *)0x40004400u)
#endif
#endif
