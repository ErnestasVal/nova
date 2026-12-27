/* g7_state.h - G7 (DMC-G7, firmware 2.2) twin of gx80_state.h for the Live-LUT (NOVA_LUT_ONLY) port.
 *
 * Same API as gx80_state.h for every st_* symbol fw.c uses. Only the hook-safety gate needs real G7
 * addresses; everything else a LUT build reaches is stubbed to a safe constant (see
 * tools/g7recover/port/STATE-PORT.md). Types and the pure string/format helpers come from gx80_state.h
 * (its address-bound sections 1-5 are compiled out by ST_NO_GX80_ADDRS).
 *
 * Anchors: resolved by STATIC analysis of decrypted_g7 against GX80 v1.3. Not yet confirmed on the camera:
 * a statefind.py live-view vs menu snapshot over the G7 windows (its defaults) is the confirmation step.
 *
 *  st_ui_app   *(u32*)0x01b6d8ec  (GX80 0x01d6dbd4)
 *      UI-app record base 0x01b6d8e8 (GX80 0x01d6dbd0). The record's 5 functions match the GX80 ones
 *      exactly (match_gx80 fingerprint 41/41 each, GX80 0x233f10/0x233fbe/0x234272/0x234298/0x23437a ->
 *      G7 0x22a14c/0x22a1fa/0x22a4ac/0x22a4d2/0x22a5b2). The getter G7 0x22a652 is the same
 *      `ldr r0,=base; ldr r0,[r0,#4]; bx lr` as GX80 0x23441a. The G7 app index is clamped to < 0xd5
 *      (GX80 < 0xda).
 *  st_ui_screen *(u16*)0x01b6d8bc (GX80 0x01d6dba0), 0x1001 = rec live view
 *      The G7 predicate 0x2a4c2e `ldr r1,=0x1b6d8bc; movs r0,#0; movw r2,#0x1001; ldrh r1,[r1]; cmp`
 *      has the same bytes as GX80 0x2b433e. The G7 predicate also accepts 0x8000.
 *  memmode     *(u32*)0x0355b18c  (GX80 0x03c5b1f4), live view = 0x1a  (GX80 0x18)
 *      The G7 memmode_get 0x2ab9c2 (twin of GX80 0x2b7076, 41/41) returns 0x1a on its live-view shortcut
 *      (GX80 returns 0x18). Otherwise it tail-calls b.w 0x8288be = postboot1 (loaded at 0x820000) +0x88be,
 *      `ldr r0,=0x355b1a8; subs r0,#0x20; ldr r0,[r0,#4]; bx lr`, the same getter shape as GX80 postboot1
 *      0x92a360 (=0x3c5b210-0x20+4). That getter is unique in G7 postboot1. The G7 mode enum is shifted
 *      the same way at every memmode_get caller: GX80 cmp #0x1b/#0x31 -> G7 #0x1e/#0x36.
 */
#ifndef G7_STATE_H
#define G7_STATE_H

#define ST_NO_GX80_ADDRS
#include "gx80_state.h"

/* ---- hook-safety gate (real G7 anchors) --------------------------------------------------------- */
static inline int st_ui_app(void)    { return (int)ST_R32(0x01b6d8ecu); }   /* 1 = shooting screen */
static inline int st_ui_screen(void) { return ST_R16(0x01b6d8bcu); }        /* 0x1001 = rec live view */
#define ST_MEMMODE_ADDR 0x0355b18c                                          /* read by fw.c via p_peek32 */
#define ST_MEMMODE_LIVE 0x1a
/* postboot1 swap funnel (fw_ready: "postboot1 resident" = its prologue word 0xb5704a40 is in place).
 * GX80 0x964408 -> G7 0x872690: same 40/40 instructions, same prologue word (unique in G7 postboot1), and the
 * RAM block it loads shifts by the same -0x700000 as memmode (0x3c05bf0 -> 0x3505b50). disp.c's SWAP_SITE
 * (M1 display ownership) is the same function. */
#define ST_PB1_FUNNEL 0x872690

/* ---- stubs (LUT_ONLY: unresolved on the G7, off the critical path) ----------------------------- */
/* Recording: the G7 is-recording predicate 0x28533c is byte-for-byte the GX80's 0x294bba (v1.2 0x294b0e); its helpers
 * 0x28532c / 0x28531c read S2 (0x01d5459c) +0x2f1 (movie) and +0x7fb (4K Photo / Post Focus), GX80 S2 +0x3d1 / +0x8f7.
 * Needed for real: nova_fs_ok() keeps NOVA off the card while the camera records (a GX80 hang, b20). */
static inline int st_recording(void)    { return ST_R8(0x01d5459cu + 0x2f1) != 0 || ST_R8(0x01d5459cu + 0x7fb) != 0; }
static inline int st_card_present(void) { return 1; }

/* exposure row: only reached by p_state_text cases 0-4, which ui.c never calls (what=5 only) */
#define ST_MODE_P 0x0b
#define ST_MODE_A 0x10
#define ST_MODE_S 0x11
#define ST_MODE_M 0x12
static inline int st_mode(void)         { return 0; }
static inline int st_tv_apex256(void)   { return 0; }
static inline int st_av_apex256(void)   { return 0; }
static inline int st_ec_thirds(void)    { return 0; }
static inline int st_shots_left(void)   { return 0; }
static inline int st_rec_seconds(void)  { return 0; }
static inline int st_battery_bars(void) { return -1; }  /* -1 = unknown, as gx80_state.h */

/* clock: the GX80 copy routine 0x2b7ec8 is not mapped on the G7; fw.c drops hh/mm anyway */
typedef struct { st_u16 year; st_u8 mon, day, hour, min, sec, pad; st_u16 w8, w10; } st_rtc_t;
static inline void st_rtc_get(st_rtc_t *t) { st_u8 *p = (st_u8 *)t; for (unsigned i = 0; i < sizeof *t; i++) p[i] = 0; }

/* touch record: not located on the G7. Point at a zero record (st = 0: no touch) instead of GX80 RAM. */
typedef struct {
    st_u16 x, y, xn, yn, st, x2, y2, x2n, y2n, st2, gest;
} st_touch_t;
static const st_touch_t st_touch_none;
#define ST_TOUCH_REC ((volatile const st_touch_t *)&st_touch_none)

#endif /* G7_STATE_H */
