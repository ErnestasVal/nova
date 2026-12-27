/* nova_g7.ld - G7 NOVA, linked at 0 and relocated at load time by the gap bootstrap into a µITRON pool-3 block
 * (tools/g7recover/port/G7-BUILD-PLAN.md). One contiguous block: text, data (initialised in place: the bootstrap loads
 * the whole file), BSS. No FAR region and no warm-restart journal on the G7. Built with --emit-relocs. */
ENTRY(nova_entry)
SECTIONS { . = 0;
  .text : { *(.text.entry) *(.text*) *(.rodata*) }
  .loadmark : { KEEP(*(.loadmark)) }
  . = ALIGN(4); __data_load = .;
  .data : { __data_start = .; *(.data*) . = ALIGN(4); __data_end = .; }
  . = ALIGN(4); __bss_start = .; .bss : { *(.bss*) *(COMMON) } . = ALIGN(4); __bss_end = .; _end = .;
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) *(.note*) } }
