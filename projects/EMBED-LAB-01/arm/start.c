/* Minimal reset code for the test images. No external libraries or board I/O. */
#include <stdint.h>
extern uint32_t start_data, end_data, load_data, start_bss, end_bss;
extern int main(void);
void _start(void);
static void halt(void) { for (;;) __asm volatile ("wfi"); }

__attribute__((section(".vectors"), used))
const uintptr_t vectors[] = {
    0x20020000u, (uintptr_t)_start, (uintptr_t)halt, (uintptr_t)halt
};

void _start(void)
{
    const uint32_t *src = &load_data;
    for (uint32_t *dst = &start_data; dst < &end_data; ++dst) *dst = *src++;
    for (uint32_t *dst = &start_bss; dst < &end_bss; ++dst) *dst = 0;
    (void)main();
    halt();
}
