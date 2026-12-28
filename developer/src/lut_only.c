/* lut_only.c -- no-op stubs for modules dropped in the NOVA_LUT_ONLY slim build (menu, pages, can,
 * theme2, opengate, expo, grain, g9grain, G9 tools, webcam). The Live-LUT image engine (feat.c) stays;
 * these satisfy its references so the slim image links and --gc-sections drops the unreferenced feature
 * code. C has no link-time signature check, so `int f(){return 0;}` satisfies int/pointer/void uses.
 * NOTE: this build LINKS and MEASURES; a runnable slim build needs real minimal LUT-selector UI
 * (Fn button + HUD overlay) in place of these stubs. Generated from the linker's undefined list. */
#ifdef NOVA_LUT_ONLY
int c24_fix_poll(){ return 0; }
int c24_poll(){ return 0; }
int c24_reason_get(){ return 0; }
int c24_set(){ return 0; }
int c24_state_get(){ return 0; }
int can_lease(){ return 0; }
int can_lease_forget(){ return 0; }
int ecm_poll(){ return 0; }
int ecm_set(){ return 0; }
int g9cs_current_crc(){ return 0; }
int g9cs_file_crc(){ return 0; }
int g9cs_init(){ return 0; }
int g9cs_restore(){ return 0; }
int g9cs_save(){ return 0; }
int g9_fnx_key_filter(){ return 0; }
int g9g_hook_off(){ return 0; }
int g9g_hook_set(){ return 0; }
int g9p_defaults(){ return 0; }
int g9p_tick(){ return 0; }
int grain_off(){ return 0; }
int grain_set(){ return 0; }
int grain_state(){ return 0; }
int menu_animating(){ return 0; }
int menu_close(){ return 0; }
int menu_compact(){ return 0; }
int menu_draw(){ return 0; }
int menu_is_open(){ return 0; }
int menu_key(){ return 0; }
int menu_open(){ return 0; }
int menu_open_classic(){ return 0; }
int menu_tick(){ return 0; }
int menu_toast(){ return 0; }
int menu_touch(){ return 0; }
int mg_grain_edit(){ return 0; }
int mg_lmonod_install(){ return 0; }
int og_fh_poll(){ return 0; }
int og_is24(){ return 0; }
int og_is24c(){ return 0; }
int og_set(){ return 0; }
int og_state(){ return 0; }
int og_uv_changed(){ return 0; }
int pages_init(){ return 0; }
int pages_lang_names(){ return 0; }
int pages_luts_changed(){ return 0; }
int sscan_off(){ return 0; }
int sscan_poll(){ return 0; }
int sscan_set(){ return 0; }
/* String helpers of menu.c: these must be REAL, not stubs. feat.c builds every run-time string with s_cat (the HUD chip
 * text, notes, NOVA.CFG); as "return 0" stubs they left each string empty (G7 stage 2: "a yellow dot, no text") and gave
 * put_kv() a null pointer to write through. Same code as menu.c. */
int fmt_int(char *d, int v) { char t[12]; int n = 0, neg = v < 0; unsigned u = neg ? 0u - (unsigned)v : (unsigned)v; do { t[n++] = (char)('0' + u % 10); u /= 10; } while (u); int k = 0; if (neg) d[k++] = '-'; while (n) d[k++] = t[--n]; d[k] = 0; return k; }
char *s_cat(char *d, const char *s) { while (*d) d++; while ((*d = *s++)) d++; return d; }
/* Variables of the dropped modules. They must be data too: feat.c reads and writes them (EXTRA_ITEMS, lut_blend), and a
 * function stub of the same name makes it read / overwrite code bytes. Defaults as in their own modules. */
int ui_lut_strength = 100, menu_touch_on = 1;                 /* menu.c */
int og_uv, ucam_hud_on, c24_fix_extra;                        /* opengate.c, usbcam.c, expo.c */
char c24_fixed[40], c24_fix_path[40];                         /* expo.c */
volatile unsigned g9_fn_hold_mask;                            /* g9_fnx.c (fw.c passes it to the key filter, stage 3) */
/* The theme T is defined in menu.c (dropped in LUT_ONLY). It MUST have real colours here, or T.text = 0 makes every
 * HUD/chip text transparent (the chip's explicit background still shows -> "overlay but no text" on the G7). Values =
 * menu.c's default theme; layout matches `theme` in menu.h (the linker binds by symbol name, so no header needed). */
struct lut_theme { unsigned bg, rail, row, row_sel, text, dim, accent, accent_text, warn, ok, line; };
struct lut_theme T = { 0xf6101013u, 0xff18181cu, 0xff1e1e23u, 0xff303038u, 0xfff2f2f5u, 0xff9696a0u,
                       0xffffc400u, 0xff141000u, 0xffff7a45u, 0xff5fd38du, 0xff3a3a42u };
int theme2_apply(){ return 0; }
int theme2_flags(){ return 0; }
int theme2_font_state(){ return 0; }
int theme2_restore(){ return 0; }
int ucam_init(){ return 0; }
int ucam_poll(){ return 0; }
#endif
