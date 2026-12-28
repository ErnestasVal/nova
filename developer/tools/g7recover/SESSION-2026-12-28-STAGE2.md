# G7 port — stage 2 HUD debugging (session 2026-12-28)

Continuation handoff. Goal this session: fix the stage-2 HUD showing **no text** ("just a background with a
yellow dot, then a green circle with a check mark, then back to the yellow dot which doesn't disappear").

## RESOLVED (Windows session, 2026-12-28) -- text confirmed on the camera

Probe #5 (after `feat_boot_apply`) wrote `k=0005 hud=1 lut=01 nluts=02 look=0000 tlen=00 t=[] ln=[V-Log L V-Gamut]`:
the LUT force took and the LUT name is populated, yet even the boot-chip string (`s_cat(b, tr("NOVA"))`) was empty.
**Root cause: `src/lut_only.c` stubbed `s_cat` (and `fmt_int`) as `int s_cat(){ return 0; }`**, so every run-time string
was empty. It also stubbed eight *variables* (`ui_lut_strength`, `og_uv`, `menu_touch_on`, `ucam_hud_on`,
`c24_fix_extra`, `c24_fix_path/c24_fixed`, `g9_fn_hold_mask`) as functions, so feat.c read and wrote code bytes.
All are now real code / data. The "next step" sections below are superseded; the proven-correct list still holds.
Text confirmed on the camera (2026-12-28).

**Chip placement (confirmed on the camera, final position (80, 68)).** The chip was cut off (186 px needed, 176 px slot) and off
centre; at a fixed (8, 232) it disappeared. A dump of the displayed OSD showed why: the G7 draws thin full-height vertical lines
at x ~39 and ~681 (edges of the picture area), so nothing at x 8 is ever free and the ownership guard hid the chip. Now the element
is only as wide as its text and `chip_scan` (`hud.c`) takes the highest empty place at x 8 or x 80 (y 48..300, 4 px gap) from
the displayed pixels, keeps it, and rescans after 600 ms of yielding (`chip_unblock`). The boot chip stays at top centre. The LUT
chip stays on screen by design (active look, `cfg.hud`). The GX80 box table in `hud.c` (`NB_INFO`) does not match the G7.

The text / OSD probes (`GTXT.TXT`, `CHIPR.RAW`, `HUD.TXT`, `OSD4.RAW`) are REMOVED; the `BRUP=1` tracer stays (off by default).
Windows build: LLVM (`winget install LLVM.LLVM`) + `pip install unicorn`, both on PATH in Git Bash, then `build_g7.sh` as is.
Everything below is history. Next: stage 3 (key selector), see "Open items".

## TL;DR — the glyph engine was never broken

Hours of static analysis + four hardware probes proved the text-rendering path is **100% correct**. The symptom
is an **empty text string at runtime**, not a drawing failure. The "yellow dot with no text" is the HUD's
default chip path drawing its background pill + yellow status square with an empty string.

## What was proven correct (do NOT re-investigate these)

1. **Static image.** `__data_end = 0x1af08`, stored image covers all const data. `asset_blob` fully populated
   (13404 nonzero bytes), `'N'` glyph valid (w=11,h=11,off=0x2070), all font-struct pointers in the reloc table
   with correct link-time addresses. `vlog_lut_name` is below `__data_end` → loaded, not zeroed. (The earlier
   "108356 B / fsz too small" theory was a **stale ELF** — disproven.)
2. **Bootstrap relocation.** `load_nova_sync` (g7boot.c:123) reads full `fsz`, relocates `v += m` correctly
   (e.g. `F_SM.g 0x15128 → 0x7b8da0` at runtime), zeroes only `[fsz,msz]` BSS. verify_reloc + emulator pass.
3. **Glyph engine on hardware.** Probe #1 drew "NOVA" into a scratch buffer in the boot thread:
   `n=0x8b gi=0x2e gw=0x0b off=0x2070 b0=0x80 adv=0x30 nz=0x00f9` → **249 non-zero pixels**. Runtime pointers
   `F_SM.g=0x7b8da0`, `asset_blob=0x7b5110` (relocated fine).
4. **`feat_draw_chip` output.** Probes #2/#3 dumped the real chip sprites (`CHIP5.RAW`/`CHIP6.RAW`) with
   **hardcoded** strings → rendered **crisp "NOVA ●●○ starting" and "✓ NOVA ready"** text. Engine + fonts +
   blend + theme colors all perfect. (PNGs were viewed; text is sharp.)
5. **Compositing.** `rows_write` (hud.c:110) stamps the sprite **verbatim** (`d[i]=v`), `g_to_osd` is uniform.
   Shapes and text go through the identical path — the display path cannot selectively drop text.

## The actual cause (probe #4, real text pipeline)

Probe #4 called the **real** `feat_chip_text(t)` (→ `tr()`/`lut_name[]`) and dumped state:
```
k=0000 hud=1 lut=00 nluts=02 look=0000 tlen=00 t=[]
```
`CHIPR.RAW` rendered from this = **exact visual match** for the user's "background with a yellow dot" (dark pill
+ yellow `T.accent` square from `feat.c:1143`, no text). So: **the string is empty, so nothing is drawn.**

- `cfg.lut = 0` at the probe point → the HUD's LUT-name branch (`feat.c:1100-1102`, needs `cfg.lut > 0`) is never
  entered → no "LUT &lt;name&gt;" text. `n_luts = 2` (LUTs *are* discovered), `cfg.hud=1`, `cfg.look=0`.
- **BUT** this probe ran *before* `feat_boot_apply` (fw.c:559). That function has the force
  `if (!cfg.lut && n_luts) cfg.lut = 1;` (**feat.c:1389**, `NOVA_G7_STAGE < 3`). So `cfg.lut` *should* become 1
  **after** the force — and then the LUT name *should* appear.

## WHERE IT STANDS — next step is already staged

The probe was **moved to run after `feat_boot_apply`** (fw.c, right after line 559) to capture `cfg.lut` + the
real chip text *post-force*. **This build is on the card** (`NOVAG7.BIN` sha `b38c5fae…`, stage2, BRUP=1).

**Next action (first thing in the Windows session):**
1. Boot the camera to live view, power off, read the card.
2. Read `a:\GTXT.TXT`. Expected to answer: did the `cfg.lut=1` force take? Is `t=[LUT ...]` now non-empty?
3. Pull `a:\CHIPR.RAW` (176×28, little-endian `0xAARRGGBB`, 19712 B) and render to PNG to *see* the chip.

### Interpreting GTXT.TXT
- **If `lut=01` and `t=[LUT <name>]` non-empty** → the string is built; if the camera *still* shows no text, the
  gap is narrow and timing/compositing-on-screen specific (next: dump the OSD front buffer at the chip rect).
- **If `lut=00` still** → the force at feat.c:1389 isn't taking (e.g. `feat_boot_apply` LUT force runs but a later
  path resets `cfg.lut`; see `feat.c:952` `cfg.lut=0` on LUT-load failure, and `feat.c:923` `feat_film_loading`).
- **If `t=[]` with `lut=01`** → `lut_name[0]` empty AND the "LUT " prefix somehow dropped; check `luts_scan` /
  `lut_name[]` population (card `.cube` enumeration `cube_list` is **guarded off for G7**, `n_cubes=0`, but the 2
  discovered LUTs are the built-in/pack LUTs — confirm their names populate `lut_name[]`).

## Probe scaffolding (remove before finalizing stage 2)

- **`feat.c`** `g7_txtprobe()` + helpers `g7_hx`/`g7_ps` — inside `#if defined(NOVA_G7) && defined(NOVA_G7_BRUP)`
  block (right after `feat_boot_apply`, ~feat.c:1415). Renders the real chip to `a:\CHIPR.RAW`, writes a state
  line to `a:\GTXT.TXT`.
- **`fw.c`** call site in `nova_bringup`, right after `if (first) feat_boot_apply();`.
- Both compile only under `BRUP=1`. The host-side raw→PNG snippet is in the session transcript (176×28, ARGB LE,
  composited over a gray checker at 5× scale).

## Build / deploy / read-back commands

Linux (this machine):
```sh
cd developer && STAGE=2 BRUP=1 sh build_g7.sh
cd .. && python3 -I developer/tools/g7recover/g7card.py stage2 /run/media/ernestasv/LUMIX
# clear stale diagnostics on the card before boot:
rm -f /run/media/.../LUMIX/{GTXT.TXT,CHIPR.RAW,BRUP.TXT}
```
Windows notes:
- The SD card is a **drive letter** (e.g. `E:\`), not `/run/media/...`. Pass that to `g7card.py`.
- Toolchain is `clang` / `ld.lld` / `llvm-nm` / `llvm-objcopy` (LLVM, cross-platform) + `python3`. `build_g7.sh`
  is a POSIX shell script — run under Git Bash / WSL, or port the handful of commands.
- `BRUP=1` is required for the probe; `STAGE=2` for the HUD build. Card iteration only (no reflash):
  `GX80LDR.BIN` + `NOVAG7.BIN` on the card root.
- Diagnostics the camera writes to the card root: `a:\GTXT.TXT`, `a:\CHIPR.RAW`, `a:\BRUP.TXT` (last char =
  furthest `nova_bringup` step; `7` = full ready), `a:\NOVA.RUN` (`starting`→`ready`).

## Open items after text is fixed
- Stage-2 HUD "doesn't disappear" (the boot chip not settling to faded-out / an empty chip staying up).
- Whether the boot chips (k5/k6) actually show their text on-screen (sprites are correct; not yet confirmed live).
- Stage 3: key selector + card `.cube` listing are implemented (HW-TEST-PLAN.md Step 5). The selector works on the
  camera, card LUTs included, and the choice survives a restart.
  Still not ported (feat.c 4K/bitrate
  `0x341302`/`0x33c83a`/`0x33dca8`).
