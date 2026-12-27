/* g7boot.ld - the G7 bootstrap in the gap 0x3c800..0x3ef00 (loader/MEMMAP.md). The SD loader reads at most 0x2800 bytes
 * to 0x3c800, checks "GXLD" at +0 and calls +9 (Thumb entry at +8). BSS + stack end below the veneers at 0x3ef00. */
ENTRY(g7boot_entry)
SECTIONS { . = 0x3c800;
  .hdr  : { LONG(0x444c5847) LONG(__file_end - 0x3c800) }
  .text : { *(.text.entry) *(.text*) *(.rodata*) }
  .data : { *(.data*) }
  . = ALIGN(4); __file_end = .;
  .bss (NOLOAD) : { __bss_start = .; *(.bss*) *(COMMON) . = ALIGN(4); __bss_end = .; }
  _end = .;
  ASSERT(__file_end - 0x3c800 <= 0x2800, "bootstrap file exceeds the loader's 0x2800-byte read window")
  ASSERT(_end <= 0x3ef00, "bootstrap overlaps the veneers at 0x3ef00")
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) *(.note*) } }
