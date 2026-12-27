/* g7_addr.h - Lumix DMC-G7 (firmware 2.2) firmware addresses for the M1 (HUD) / M2 (key selector) port.
 *
 * Used only when building with -DNOVA_G7. Each shared source file keeps its GX80 v1.2 values in place and switches
 * to these under NOVA_G7, so the GX80 build is byte-identical and port13/mkv13.py keeps seeing the same GX80 literals.
 * This file holds only G7 values and is on mkv13's skip list (tools/port13/extract_addrs.py), like fwid.h.
 *
 * Evidence for every value: tools/g7recover/port/M1M2-FEASIBILITY.md, STATE-PORT.md, LUT-ENGINE.md, loader/MEMMAP.md.
 * "fn" = enclosing function fingerprint-matched (fmap.py), "bytes" = masked context match (sitematch.py), "live" =
 * confirmed by a read-only read on the owner's camera, "lit" = the literal the matched G7 twin loads.
 * NOT YET RUN ON A CAMERA.
 */
#ifndef G7_ADDR_H
#define G7_ADDR_H

/* hardware test stage (tools/g7recover/HW-TEST-PLAN.md, build_g7.sh STAGE=n): 1 = Live LUT only (no HUD, no key hook,
 * a LUT forced on), 2 = + HUD (display ownership), 3 = + key selector (the full M1/M2 build) */
#ifndef NOVA_G7_STAGE
#define NOVA_G7_STAGE 3
#endif
#define G7_MEMMODE        0x0355b18cu /* = g7_state.h ST_MEMMODE_ADDR (live: 0x1a in live view) */
#define G7_MEMMODE_LIVE   0x1au

/* ================= image engine (Live LUT): LUT-ENGINE.md ================= */
#define G7_IP_SITE        0xf0812u    /* bl 0xfd610 (GX80 0xe6842 bl 0xf7024): 8/8 context, instruction-identical */
#define G7_IP_SITE_H0     0xf00cu     /* original halfwords 0c f0 fd fe */
#define G7_IP_SITE_H1     0xfefdu
#define G7_IP_ORIG        { 0x0c, 0xf0, 0xfd, 0xfe }
#define G7_IP_GETTER      0xfd610u    /* register-image getter (GX80 0xf7024), instruction-identical */

/* ================= M2: key input (M1M2-FEASIBILITY.md) ================= */
#define G7_KEY_SCAN       0x2c8c8au   /* GX80 0x164f82: the only caller of all three helper twins */
#define G7_KEY_SITE       0x2c9016u   /* GX80 0x1651da: its only call site, `ldr r0,=KS; bl; ldrb r0,[r4,#8]` */
#define G7_KEY_SITE_ORIG  0xfe38f7ffu /* bl 0x2c8c8a as a word (bytes ff f7 38 fe) */
#define G7_ST_KS          0x01dbe4fcu /* key-scan struct (GX80 0x01fc88bc); live: +0x00 held keys, dials +0x26/+0x2a */
#define G7_K_FN2          0x20000u    /* live: Q.MENU/Fn2 (GX80 0x80); all other K_ bits as on the GX80 */

/* plain numbers for the assembler (tramp.S): no C suffixes, Thumb bit set */
#define G7_ASM_KEY_BACK   0x2c8c8b    /* = G7_KEY_SCAN | 1 */
#define G7_ASM_IP_FN      0xfd611     /* = G7_IP_GETTER | 1 */
#define G7_ASM_TOUCH_FN   0x2fd115    /* touch poll (GX80 0x3700f6); the touch hook itself is off on the G7 */

/* ================= kernel / platform ================= */
#define G7_ST_S2          0x01d5459cu /* UI/camera working struct S2 (GX80 0x01f5d0c8): recording predicate 0x28533c */
#define G7_S2_REC_MOVIE   0x2f1       /* GX80 +0x3d1 */
#define G7_S2_REC_BURST   0x7fb       /* GX80 +0x8f7 (4K Photo / Post Focus) */
#define G7_TCB_BASE       0x01b004b4u /* task control blocks, stride 0x144 (task creator 0x2d608 = GX80 0x2d900, same code) */
#define G7_REF_MPL        0x339c8u    /* GX80 0x33c68, 41/41 */
#define G7_PGET_MPL       0x2e724u    /* GX80 0x2ea1c, 31/40, same shift */
#define G7_REL_MPL        0x2ef4cu    /* GX80 0x2f244, 41/41 */
#define G7_FS_REMOVE      0x2cb066u   /* GX80 0x2da8a6 (v1.3 0x2da952), fn 41/41 */
#define G7_FS_LSEEK       0x2bf352u   /* GX80 0x317902 = sdk/g7.h fs_seek */
#define G7_FS_FIND_FIRST  0x2b121au   /* GX80 0x2baaea: same prologue, body and 0xa401 error */
#define G7_FS_FIND_CLOSE  0x2b1392u   /* GX80 0x2bac64: same shape (helper call, cmp #2, 0xa401) */
#define G7_FS_GET_VOLUME  0x2b1676u   /* GX80 0x2baf3a: same logic, inner call inlined */
#define G7_DC_CLEAN_INV   0x40d600u   /* GX80 0x434028 (ARM), sdk/g7.h dcache_clean_invalidate */
#define G7_UI_REDRAW      0x2def60u   /* GX80 0x2bd114 (v1.3 0x2bd1c0), fn 41/41 + bytes */

/* ================= branch veneers (G7-BUILD-PLAN.md) ================= */
#define G7_VENEER_BASE    0x0003ef00u /* 32 x 8 bytes up to the loader blob 0x3f000: ldr.w pc,[pc,#0]; .word target */
#define G7_VENEER_N       32          /* within bl/b.w reach of every hook site; the bootstrap must end below this */

/* ================= M1: display ownership (disp.c) ================= */
#define G7_SWAP_SITE      0x872690u   /* swap funnel (GX80 0x964408): 40/40, same prologue word 0xb5704a40, unique */
#define G7_SWAP_CONT      0x872695u   /* continue at +4 (Thumb) */
#define G7_SWAP_LIT       0x03505b50u /* literal the displaced ldr loads (GX80 0x03c05bf0): lit x6 */
#define G7_SWAP_LIT_ASM   "0x03505b50" /* the same two values as assembler words (no C suffix) */
#define G7_SWAP_CONT_ASM  "0x00872695"
#define G7_SWAP_WRAP      0x869a78u   /* GX80 0x972e5a, push {r3,r4,r5,lr}; the funnel's only caller */
#define G7_SWAP_WRAP_BL   0x869a86u   /* GX80 0x972e68: bl funnel */
#define G7_SWAP_WRAP_BL_H0 0xf008u    /* its halfwords (GX80 0xf7f1 0xface) */
#define G7_SWAP_WRAP_BL_H1 0xfe03u
#define G7_VIS_ORIG       { 0xda, 0xf0, 0x6f, 0xff }   /* bl 0x1b35a2 at G7_VIS_SITE (GX80 02 f7 b1 fd) */
#define G7_VIS_SITE       0xd86c0u    /* GX80 0x2b583c: bl plane-enable inside the visibility applier */
#define G7_VIS_APPLY      0x1b35a3u   /* GX80 0x1b83a3 plane-enable apply (fn 41/41, bytes agree), Thumb */
#define G7_SRC_SITE0      0x867f28u   /* GX80 0x970f78 (fn 0x867ec4 +0x64, same offset), bl 0xd9740 */
#define G7_SRC_SITE0_ORIG { 0x71, 0xf4, 0x0a, 0xf4 }
#define G7_SRC_SITE1      0x8693dau   /* GX80 0x97249c (fn 0x8692da +0x100, same offset), bl 0xd9740 */
#define G7_SRC_SITE1_ORIG { 0x70, 0xf4, 0xb1, 0xf1 }
#define G7_SET_SRC        0xd9741u    /* AVIO_PLANE_SetGfxDisplaySource (GX80 0xd027b), fn 41/41, Thumb */
#define G7_LOCK_ACQ       0xd85c1u    /* spinlock acquire (GX80 0x2b5781), Thumb */
#define G7_LOCK_REL       0xd9d27u    /* spinlock release (GX80 0x2b5b21), Thumb */
#define G7_LOCK_ID        0x12u       /* the display lock: 0x12 on the G7, 0x13 on the GX80 (0xd96d8 vs 0x2b59d6) */
#define G7_VIS_REAPPLY    0xd864bu    /* visibility applier (GX80 0x2b57bb), line-for-line, Thumb */
#define G7_VIS_CACHE      0x01b75ddcu /* cached combined mask per output (GX80 0x01d761d8) */
#define G7_VIS_DMODE      0x01b75e18u /* per-output UI-plane mode: cache + 0x3c (GX80 cache + 4 = 0x01d761dc) */
#define G7_EGL_WAIT_CLIENT 0x8b77f3u  /* GX80 0x98b31f, fn 41/41 + bytes, Thumb */
/* return addresses of the swap wrapper's callers (disp.c site_of), paired 6:6 in order */
#define G7_RET_BEGIN_LCD   0x86911au  /* GX80 0x9721dc */
#define G7_RET_BEGIN_TV    0x86912eu  /* GX80 0x9721f0 */
#define G7_RET_PRESENT_LCD 0x869462u  /* GX80 0x972532 */
#define G7_RET_PRESENT_TV  0x869474u  /* GX80 0x972546 */
#define G7_RET_RESYNC_LCD  0x869562u  /* GX80 0x97264e */
#define G7_RET_RESYNC_TV   0x8695a8u  /* GX80 0x97269a */

/* ================= M1: screen and OSD (live) ================= */
#define G7_OSD0           0x04f48d00u /* live: planes 0x300000 apart, 1024x768, 720 visible, 0xRRGGBBAA */
#define G7_OSD1           0x05248d00u
#define G7_OSD_STRIDE     4096u       /* GX80 5120 */
#define G7_SCR_LCD        0x036c77dcu /* screen entry (GX80 0x03dc3058): lit x7; live: 720x480 on 1024x768, +0x2c record */
#define G7_SCR_TV         0x036c7814u /* (GX80 0x03dc3090), same +0x38 spacing */
#define G7_TVSCREEN       0x03505488u /* TV block 0x0350546c + 0x1c (GX80 0x03c0543c); live: -1 without HDMI */
#define G7_REC_LO         0x03500000u /* sanity bounds for screen records (GX80 0x03c00000..0x03e14000: startup region */
#define G7_REC_HI         0x03714000u /*   0x3c00000 -> G7 0x3500000, same -0x700000 shift; live record 0x036c772c inside) */
#define G7_SHADOW_D       0x01b91870u /* register shadow, LCD block +0x120 (GX80 v1.3 0x01d93650): lit x10 */
#define G7_UI_APP         0x01b6d8ecu /* = g7_state.h st_ui_app (live) */
#define G7_UI_SCREEN      0x01b6d8bcu /* = g7_state.h st_ui_screen (live) */
#define G7_UI_MSG         0x01b6d8c6u /* u16 firmware message number (GX80 0x01d6dbaa): lit x7, = ui_screen + 0xa as on GX80 */
#define G7_IMG_TAB        0x036e6be0u /* image rects, monitor style (GX80 0x03dfc1ac): lit x8 */
#define G7_HUD_3DFCE90    0x036e78c0u /* (GX80 0x03dfce90), same +0xce4 spacing: lit x4 */
#define G7_TOUCH_HIT      0x036ed8c0u /* touch hit regions (GX80 0x03e035f0): lit x6 */

/* Not ported (the G7 build leaves these features off): touch hook (GX80 0x182408 / poll 0x3700f6 -> G7 0x2fd114 found,
 * site not), the HUD's DISP-mode layout from settings S/S2 (G7 settings layout differs: fixed layout),
 * native.c / pstyle.c (camera-menu and photo-style integration), and the feat.c firmware patches outside Live LUT
 * (29:59 limit 0xbe23e, 4K/bitrate 0x33c83a/0x33dca8/0x341302, ALC 0x1d6fd78, LED 0x243c2e). */

#endif /* G7_ADDR_H */
