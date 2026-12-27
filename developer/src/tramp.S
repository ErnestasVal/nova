#ifdef NOVA_G7
#include "g7_addr.h"
#endif
    .syntax unified
    .thumb
    .text
    .global key_tramp
    .thumb_func
key_tramp:                          @ replaces "bl 0x164f82" at 0x1651da: r0 = firmware key struct
    push {r4, lr}
    mov r4, r0
    ldr r12, key_back
    blx r12                         @ the real key scan
    mov r0, r4
    bl key_after
    pop {r4, pc}
    .align 2
#ifdef NOVA_G7
key_back: .word G7_ASM_KEY_BACK
#else
key_back: .word 0x164f83
#endif

    @ flip_tramp (the present hook at 0x966d08) moved to hud.c (hud_tramp): the HUD compositor owns that site now

    .global ip_tramp
    .thumb_func
ip_tramp:                           @ replaces "bl 0xf7024" at 0xe6842: r0 = type, r1 = index -> r0 = register image
    push {r4, r5, r6, lr}
    mov r4, r0
    ldr r12, ip_fn
    blx r12                         @ the firmware's own lookup
    mov r5, r0
    mov r1, r4
    bl ip_edit                      @ ip_edit(image, type): must be short and re-entrant (IP tasks 34/35)
    mov r0, r5
    pop {r4, r5, r6, pc}
    .align 2
#ifdef NOVA_G7
ip_fn: .word G7_ASM_IP_FN
#else
ip_fn: .word 0xf7025
#endif

    .global nv_store32
    .thumb_func
nv_store32:                         @ void nv_store32(u32 addr, u32 value): one 32-bit store, also to an unaligned address
    str r1, [r0]
    bx lr
    .global nv_icache_all
    .thumb_func
nv_icache_all:                      @ invalidate the instruction cache and branch predictor on ALL cores (inner shareable)
    movs r0, #0
    mcr p15, 0, r0, c7, c1, 0       @ ICIALLUIS
    mcr p15, 0, r0, c7, c1, 6       @ BPIALLIS
    dsb
    isb
    bx lr

    .global touch_tramp
    .thumb_func
touch_tramp:                        @ replaces "bl 0x3700f6" at 0x182408 (task 14): r0 = touch record, r1 = 0 -> r0 = "new event"
    push {r4, lr}
    ldr r12, touch_fn
    blx r12
    bl touch_after                  @ int touch_after(int new_event): what the firmware should see
    pop {r4, pc}
    .align 2
#ifdef NOVA_G7
touch_fn: .word G7_ASM_TOUCH_FN
#else
touch_fn: .word 0x3700f7
#endif
