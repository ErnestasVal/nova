/* m0.ld - G7 M0 prototype layout (sizing only, NOT flash-ready).
 * The loader reads the file to LOAD, checks "GXLD" at +0 and calls LOAD+9 (Thumb entry at +8).
 * Everything (file + BSS) must stay inside the gap 0x3c518..0x3f000: the loader blob itself lives at 0x3f000. */
ENTRY(m0_entry)
SECTIONS { . = 0x3d000;
  .hdr  : { LONG(0x444c5847) LONG(__file_end - 0x3d000) }
  .text : { *(.text.entry) *(.text*) *(.rodata*) }
  .data : { *(.data*) }
  . = ALIGN(4); __file_end = .;
  .bss (NOLOAD) : { __bss_start = .; *(.bss*) *(COMMON) . = ALIGN(4); __bss_end = .; }
  _end = .;
  ASSERT(_end <= 0x3f000, "M0 does not fit below the loader blob at 0x3f000")
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) *(.note*) } }
