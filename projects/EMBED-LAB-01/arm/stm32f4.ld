/* Shared, simulation-only Cortex-M4 image. */
ENTRY(_start)
MEMORY {
    FLASH (rx) : ORIGIN = 0x08000000, LENGTH = 1M
    RAM (rwx)  : ORIGIN = 0x20000000, LENGTH = 128K
}
SECTIONS {
    .vectors : { KEEP(*(.vectors)) } > FLASH
    .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
    .data : {
        start_data = .;
        *(.data*)
        . = ALIGN(4);
        end_data = .;
    } > RAM AT > FLASH
    load_data = LOADADDR(.data);
    .bss (NOLOAD) : {
        start_bss = .;
        *(.bss*) *(COMMON)
        . = ALIGN(4);
        end_bss = .;
    } > RAM
    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) }
}
