# Slim G7 NOVA — fitting a Live-LUT build into the ~500 KiB program tail

The one memory region confirmed safe on the G7 is the program's free tail **`0x7a2ef4..0x820000` =
500.3 KiB** (see `loader/MEMMAP.md`). Full NOVA is ~565 KiB image + ~428 KiB BSS = ~1 MB, so it does not
fit. A slimmed, **Live-LUT-focused** build does — because the user's priority, Real-Time LUTs, is the
*cheapest* feature to keep: applying a LUT is a small hook in the image pipeline, not the menu.

## Why Live LUTs are cheap
`feat.c`'s "live image engine" (`feat.c:553`, `lut3d_apply_packed` at `:602`) edits the hardware 3D-LUT
register image before every push. That hook needs only: `lut3d.c` (register encoders), `lutc.c` (LUT
maths), `cube.c` (`.cube` parsing for card LUTs), `looks.c` (V-Log/base), `vlogluts.h`, and a small list
(`filmdb`/`lutgroups`). The LUT *data* (`NOVALUTS.BIN`, 326 tables; `.cube` files) are **card files read
on demand**, not part of the image — they do not count against the 500 KiB.

The expensive part is the **full touch menu** (`menu.c`+`pages.c`+`can.c`+`ui.c` and the **138 KiB band
buffer** + HUD sprites in BSS). So the fit comes down to *how the user picks a LUT*.

## Keep / drop for a Live-LUT slim build
**Keep (LUT core):** `fw`, `lut3d`, `lutc`, `cube`, `looks`, the LUT subset of `feat`, `filmdb`,
`vlogluts`, minimal `gfx`, minimal `i18n`.
**Drop (build.sh `LIST` minus these; S9=0 already stubs the S9 menu):**
`s9menu`+`natmenu`+`g9menu` (~106 KiB + glyphs), `theme2` (+120 KiB FAR pool), all `g9_*` handling tools
(~31 KiB), `grain`+`monograin`+`g9grain`, `usbcam` (+144 KiB webcam ring), `opengate`, `expo`.

## Two UI tiers
1. **Minimal selector (fits the tail outright).** No full menu: pick/cycle LUTs with an **Fn button**
   (keep a trimmed `g9_fnx`) and show the current LUT + opacity in a small **HUD overlay** (`hud.c`,
   which draws only where the firmware leaves blanks — far lighter than the menu). Drop `menu`, `pages`,
   `can`, `ui`. Estimated footprint ~**250–400 KiB** total (code ~150–250 KiB + stack 32 KiB + a
   ~40–64 KiB `.cube`-conversion scratch instead of the 138 KiB band + the `cube_cache`). **Fits.**
2. **Full touch menu (film shelf, previews).** Adds `menu`/`pages`/`can`/`ui` + the 138 KiB band buffer +
   HUD sprites + label slots. Pushes total to ~750–800 KiB → **does not fit the tail**; needs the
   **split load** (image in the 500 KiB tail, BSS in a separately-validated free region — see MEMMAP.md),
   or a smaller band buffer (render in narrower bands).

## Recommendation
Target **tier 1** first: a Live-LUT G7 NOVA with an Fn/HUD selector fits the one safe region with
headroom and avoids the unsolved big-BSS placement problem entirely. The touch menu can come later via
split load once a second safe region is validated.

## Measured sizes (real GX80 builds; code size ≈ the G7's)
Built with LLVM `armv7a-none-eabi`. The GX80 image size is a valid proxy for the G7 (same sources).

| build | NOVA.BIN (file) | total incl BSS (`_end`-base) | vs 500.3 KiB tail |
|---|---|---|---|
| full release | 636156 B = **621 KiB** | ~1030 KiB | file over |
| `S9=0` | 503872 B = **492.1 KiB** | ~964 KiB (BSS 367 KiB) | **file FITS**, BSS overflows |

`S9=0` section breakdown: `.text` 486 KiB, `.data` 6.5 KiB, `.bss` 367 KiB. Biggest symbols:
`band` 138 KiB (BSS, menu render), `asset_blob` 134 KiB (text, fonts/icons), `pool` 120 KiB (BSS,
theme2), `slot0` 24 KiB + `nova_stack` 24 KiB + `spr_chip` 20 KiB (BSS), `cube_cache` 15 KiB (BSS, **keep**).

**So the `S9=0` *file* already fits the tail (492 < 500 KiB) without even dropping the menu/theme/webcam.**
The remaining problem is BSS (367 KiB). The two biggest BSS items are droppable for a Live-LUT build:
`band` 138 KiB (needs the full menu) + `pool` 120 KiB (theme2) = **258 KiB**, which takes BSS to ~109 KiB.
A Live-LUT-minimal build (no menu/theme/webcam/G9, smaller font set) is therefore well under the 500 KiB
tail for **file + BSS together** — no split load needed. Exact figure needs a `NOVA_LUT_ONLY` build flag
that stubs those modules (the way `-DNOVA_NO_S9` stubs the S9 menu); dropping a module from `build.sh`'s
`LIST` without a stub fails to link (e.g. `theme2_apply` undefined).

Fixed in passing: the `S9=0` build was broken (`i18n.c` called `nm_language()` from the dropped
`natmenu.c`); guarded under `NOVA_NO_S9`.

## `NOVA_LUT_ONLY` implemented and measured (`LUT_ONLY=1 ./build.sh`)
Added a build flag that keeps the Live-LUT core + renderer + HUD and drops the full menu, camera-menu
theme, webcam, grain and the G9 tools; `src/lut_only.c` no-op-stubs their 64 exported symbols so the
slim image links and `--gc-sections` drops the unreferenced feature code.

| build | NOVA.BIN (file) | total incl BSS | vs 500.3 KiB tail |
|---|---|---|---|
| full | 621 KiB | ~1030 KiB | over |
| `S9=0` | 492 KiB | ~964 KiB | file fits |
| **`LUT_ONLY=1`** | **291 KiB** | **~536 KiB** (BSS 243 KiB) | **file fits; total ~36 KiB over** |

`LUT_ONLY` BSS: `band` **138 KiB** (render band), `nova_stack` 24 KiB, `spr_chip` 20 KiB (HUD), `E`
15 KiB, `cube_cache` 15 KiB (keep). text: `asset_blob` 134 KiB (fonts) dominates. So the file fits with
huge headroom; **the only thing keeping file+BSS over the tail is the 138 KiB band buffer.** Rendering in
narrower bands (e.g. 69 KiB) takes the total to ~467 KiB → **fits**; a smaller font set is a second lever.

NOTE: this build LINKS and MEASURES. A *runnable* slim NOVA needs a real minimal LUT selector (Fn button
+ HUD overlay) in place of `lut_only.c`'s stubs, and the band-buffer shrink.
