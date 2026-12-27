@ m0.S - G7 M0 prototype trampolines (sizing only, NOT flash-ready)
    .syntax unified
    .thumb
    .text

    .global ip_tramp
    .thumb_func
ip_tramp:                           @ replaces "bl 0xfd610" at 0xf0812: r0 = type, r1 = index -> r0 = register image
    push {r4, r5, r6, lr}
    mov r4, r0
    ldr r12, ip_fn
    blx r12                         @ the firmware's own getter
    mov r5, r0
    mov r1, r4
    bl ip_edit                      @ ip_edit(image, type): short, re-entrant (runs on two cores)
    mov r0, r5
    pop {r4, r5, r6, pc}
    .align 2
ip_fn: .word 0xfd611

    .global m0_store16x2
    .thumb_func
m0_store16x2:                       @ (addr, h0, h1): second halfword first, then the first (as fw.c)
    strh r2, [r0, #2]
    strh r1, [r0]
    bx lr

    .global m0_icache_all
    .thumb_func
m0_icache_all:                      @ invalidate I-cache + branch predictor on all cores (inner shareable)
    movs r0, #0
    mcr p15, 0, r0, c7, c1, 0
    mcr p15, 0, r0, c7, c1, 6
    dsb
    isb
    bx lr
