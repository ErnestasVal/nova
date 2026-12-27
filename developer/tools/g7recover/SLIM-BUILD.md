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

## Caveat — numbers are estimates
No LLVM cross toolchain is installed here (`build.sh` needs clang/ld.lld/llvm-objcopy/llvm-nm for
`armv7a-none-eabi`), so the sizes above come from the GX80 build breakdown (ENGINEERING-NOTES) and the
module map, not a real G7 build. To get exact figures: install LLVM, then
`FLAVOUR=release S9=0 ./build.sh` and trim `LIST` in `build.sh` to the keep-set, reading `_end` vs the
tail top `0x820000`.
