@ g7boot_s.S - G7 bootstrap helpers (see g7boot.c)
    .syntax unified
    .thumb
    .text
    .global g7b_store16x2
    .thumb_func
g7b_store16x2:                      @ (addr, h0, h1): second halfword first, then the first (sites are 2-aligned)
    strh r2, [r0, #2]
    strh r1, [r0]
    bx lr
    .global g7b_icache_all
    .thumb_func
g7b_icache_all:                     @ invalidate I-cache + branch predictor on all cores (inner shareable)
    movs r0, #0
    mcr p15, 0, r0, c7, c1, 0
    mcr p15, 0, r0, c7, c1, 6
    dsb
    isb
    bx lr
