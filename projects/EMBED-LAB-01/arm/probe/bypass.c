/* Diagnostic variant: skip the oscillator/PLL wait and retain the original BRR.
   This tests the emulated UART path only. It does not validate the baud rate. */
void set_sysclk_to_168(void) {}
