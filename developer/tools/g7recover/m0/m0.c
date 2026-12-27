/* m0.c - G7 "M0" headless Live-LUT probe: the smallest NOVA that proves the LUT engine runs on the G7.
 *
 * PROTOTYPE FOR SIZING. NOT FLASH-READY. It only exists to answer "does a headless M0 fit the one G7 RAM gap
 * that looks untouched" (0x3c518..0x3f000, see ../loader/MEMMAP.md). Nothing here has run on a camera.
 *
 * What it does (all G7 fw 2.2 addresses, evidence in ../port/ (*.md) and src/g7_state.h):
 *   entry (called by the SD loader at boot, r0 = loader status 0x3f100): zero BSS, create one task, return.
 *   task: wait until the camera is on its live-view shooting screen for 2 s
 *         (st_ui_app 0x01b6d8ec == 1, memmode 0x0355b18c == 0x1a, postboot1 funnel 0x872690 resident),
 *         build one fixed LUT, then patch the image-engine call 0xf0812 (bl 0xfd610) to bl ip_tramp.
 *   ip_edit: on every register-image push, write the LUT into section +0x14e4 (lut3d_apply_packed).
 * No UI, no files, no keys. Pull the card and power-cycle to get a stock camera back.
 */
#include "g7.h"
#include "lut3d.h"

#define SITE        0xf0812u            /* bl 0xfd610 in the image engine (G7), halfword aligned */
#define SITE_H0     0xf00cu             /* original bytes 0c f0 fd fe */
#define SITE_H1     0xfefdu
#define UI_APP      0x01b6d8ecu
#define MEMMODE     0x0355b18cu
#define MEMMODE_LV  0x1au
#define PB1_FUNNEL  0x872690u
#define PB1_WORD    0xb5704a40u

#define RD32(a) (*(volatile u32 *)(a))
#define RD16(a) (*(volatile u16 *)(a))

extern void ip_tramp(void);
extern void m0_store16x2(u32 addr, u32 h0, u32 h1);
extern void m0_icache_all(void);

static u16 packed[LUT3D_PACKED_U16] __attribute__((aligned(4)));
static u8 lut[LUT3D_NODES * 3];
static T_CTSK ck;
/* Own stack: the kernel's allocator (used for stk = NULL) is a 4 KiB heap (0x30a46 -> 0x31128 size 0x1000) that may
 * already be full after boot, so acre_tsk could fail. */
static u32 m0_stack[0x800 / 4] __attribute__((aligned(8)));
volatile u32 m0_state, m0_calls;        /* readable over USB: 1 waiting, 2 hooked, 0x8xxx refusal code */

void ip_edit(u8 *image, u32 type)
{
    (void)type;
    m0_calls++;
    if (image) {
        lut3d_apply_packed(image, packed, 0x4d300001u);
        lut3d_set_flags(image, 0x07);   /* absolute Y/Cb/Cr: with 0x05 the GX80 applied only the chroma part (ENGINEERING-NOTES) */
    }
}

static void code_patch(u32 h0, u32 h1)
{
    u32 s = irq_lock();
    m0_store16x2(SITE, h0, h1);
    irq_restore(s);
    dcache_clean((void *)(SITE & ~0x3fu), 0x80);
    m0_icache_all();
}

static int site_is_orig(void) { return RD16(SITE) == SITE_H0 && RD16(SITE + 2) == SITE_H1; }

static void bl_to(u32 dst, u32 *h0, u32 *h1)
{
    u32 off = (dst & ~1u) - (SITE + 4);
    u32 s = (off >> 24) & 1, i1 = (off >> 23) & 1, i2 = (off >> 22) & 1;
    *h0 = 0xf000u | (s << 10) | ((off >> 12) & 0x3ffu);
    *h1 = 0xd000u | (((~(i1 ^ s)) & 1u) << 13) | (((~(i2 ^ s)) & 1u) << 11) | ((off >> 1) & 0x7ffu);
}

static int camera_ready(void)
{
    u32 sw = RD32(PB1_FUNNEL);
    return RD32(UI_APP) == 1 && RD32(MEMMODE) == MEMMODE_LV && sw == PB1_WORD;
}

/* One obvious, harmless look: 50% saturation and a slight warm shift (6-bit Y/Cb/Cr, neutral chroma 32). */
static u8 clip63(int v) { return (u8)(v < 0 ? 0 : v > 63 ? 63 : v); }
static void build_lut(void)
{
    for (int iy = 0; iy < 9; iy++)
        for (int icb = 0; icb < 9; icb++)
            for (int icr = 0; icr < 9; icr++) {
                u8 *e = lut + ((iy * 9 + icb) * 9 + icr) * 3;
                int y = 8 * iy, cb = 8 * icb, cr = 8 * icr;
                e[0] = clip63(y);
                e[1] = clip63(32 + ((cb - 32) >> 1) - 2);
                e[2] = clip63(32 + ((cr - 32) >> 1) + 2);
            }
    lut3d_pack(packed, lut);
}

static void m0_task(u32 exinf)
{
    (void)exinf;
    int stable = 0;
    m0_state = 1;
    for (;;) {
        dly_tsk(100);
        stable = camera_ready() ? stable + 1 : 0;
        if (stable >= 20) break;                         /* 2 s on the live-view screen */
    }
    if (!site_is_orig()) { m0_state = 0x8001; for (;;) dly_tsk(1000); }   /* not the bytes we expect: do nothing */
    build_lut();
    u32 h0, h1; bl_to((u32)&ip_tramp, &h0, &h1);
    code_patch(h0, h1);
    m0_state = 2;
    for (;;) dly_tsk(1000);
}

__attribute__((section(".text.entry"))) int m0_entry(void *status)
{
    (void)status;
    extern u32 __bss_start[], __bss_end[];
    /* warm restart (power switch keeps RAM): a previous instance may have left the site patched. The loader just
     * re-copied identical code, so put the original call back before anything else. */
    if (!site_is_orig() && RD16(SITE) != SITE_H0) {
        u32 h0, h1; bl_to((u32)&ip_tramp, &h0, &h1);
        if (RD16(SITE) == h0 && RD16(SITE + 2) == h1) code_patch(SITE_H0, SITE_H1);
    }
    for (u32 *p = __bss_start; p < __bss_end; p++) *p = 0;
    ck.tskatr = 2; ck.exinf = 0; ck.task = m0_task; ck.itskpri = 150; ck.stksz = sizeof m0_stack; ck.stk = m0_stack;
    return acre_tsk(&ck);
}
