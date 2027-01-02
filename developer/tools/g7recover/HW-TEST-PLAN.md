# G7 NOVA — hardware test plan (M1 HUD + M2 key selector + Live LUT)

> **Results so far** (owner's DMC-G7, firmware 2.2)
>
> | Step | Result |
> |---|---|
> | 0, read-only baseline | Pass, 2026-12-28 |
> | 1, loader install | The loader works, 2026-12-28 |
> | 2, starter alone | Found a crash, which led to a redesign (`BOOTSTRAP-DEBUG.md`). The redesigned starter works. The corrupted-file case has only been checked in emulation |
> | 3, Live LUT | The LUT is applied in live view |
> | 4, LUT name on the screen | Works; position approved by the owner |
> | 5, button, card LUTs, saved choice | Works, 2026-12-29 |
> | 6, soak | **Not done** |
>
> "Works" is the owner's report for the main function. Not every pass criterion below was recorded separately. The text
> below is the original plan: since the redesign NOVA lives in the program tail, not in the pools, and the starter no longer
> writes `G7BOOT.LOG`.

Written 2026-12-27, before any hardware test. Every step below needs the owner's explicit go-ahead **at that step**;
approval of one step does not carry over to the next. Stop at the first unexpected result.

## What is already proven offline (no camera)
- Every firmware address M1/M2 use has a G7 value with evidence (`port/M1M2-FEASIBILITY.md`, `src/g7_addr.h`); RAM
  anchors, key bits, OSD planes and pool usage were confirmed with read-only reads on this camera.
- `build_g7.sh` passes: GX80-address scan clean, pool budgets met (163 / 61.6 / 56.3 KiB in pools 3 / 4 / 11),
  relocation byte-identical to real links at three pool addresses, bootstrap emulated 20/20 (normal boot, warm
  restart, corrupted file, full pool, missing file).
- Not proven: the real firmware calls at boot time, the hooks running live, the HUD drawing, the key hook, and the
  loader install itself.

## Safety nets (in order of reach)
1. **Remove the card** (or delete `GX80LDR.BIN` / `NOVAG7.BIN`): the loader finds no file and boots the camera stock.
   Covers every failure *after* the loader install, including a crash in the bootstrap or relocation.
2. **Crash skip (NOVA itself):** NOVA writes `a:\NOVA.RUN` = `starting` just before installing its hooks and `ready`
   once settled. If the previous start never reached `ready`, the next start writes `skipped` and installs nothing; the
   start after that tries again. Covers a crash during NOVA's bring-up.
3. **Safe start:** hold **DISP** while the card mounts: NOVA does nothing (G7 DISP bit `0x800`, confirmed).
4. **Stock firmware reflash** with the camera's own update procedure (`G7___V22.bin`): the way back from the loader
   install. Confirm the file and the procedure work **before** step 1.
The bootstrap itself checks the file (magic, sizes, checksum) and the pools' free margins, and on any failure gives
its blocks back and leaves the camera stock.

## Pre-work before step 1 (code, no camera)
- **P1 DONE — bootstrap log to the card.** `g7boot_st` lives at ~`0x3d9xx`, and service-mode reads below `0x4c0000` hang the
  camera, so the bootstrap's status cannot be read over USB. It should write its step/why/block addresses to
  `a:\G7BOOT.LOG` at the end of its task (success or failure). NOVA's own `NOVA.RUN` and its state are readable once
  it runs (they live in the pool-3 block, `0x27…`, which reads safely).
  Done: one line `G7BOOT step= why= main= far= scr= nrel= restored=` (hex) on every outcome, written before NOVA's
  entry on success. The bootstrap now also **waits for the live-view screen** (UI app 1 + memmode 0x1a for 1 s, at most
  30 s, else why 9) before touching the card or the pools. why codes: 1 no NOVAG7.BIN, 2 bad header, 3 sizes over
  budget, 4 a pool without its margin, 5/6 short read, 7 bad relocation offset, 8 checksum, 9 no live view.
- **P2 DONE — stage switch.** NOVA installs the image-engine hook, the display/HUD hooks and the key hook in one bring-up.
  Add a G7 build stage (`build_g7.sh STAGE=1|2|3`): 1 = Live LUT only (image-engine hook; fixed LUT, no HUD, no key
  hook), 2 = + HUD (display ownership hooks), 3 = + key selector. Each stage is a separate `NOVAG7.BIN`.
  Done: `STAGE=n sh build_g7.sh` -> `out/g7/stage<n>/` (GX80LDR.BIN + NOVAG7.BIN). Checked in the binaries: stage 1
  `hud_install` returns at once and forces a LUT on if NOVA.CFG selects none; the key-hook site appears only in stage 3.
  All three stages pass the full chain (scan, budgets, relocation proof, bootstrap emulation 6 scenarios).
- **P3 installer entries.** The loader (`loader/loader_g7.json`, regenerated for `0x3c800` / `0x2800`) must be wired
  into the installer's G7 target and reviewed. Not prepared yet; the owner decides when.

## Steps

### Step 0 — read-only baseline (camera in service mode, no install)
Repeat `poolscan.py --watch` in modes not yet measured (high-speed FHD, 4K Photo / Post Focus, Wi-Fi, record start /
stop), especially **pool 11** (tightest: ~25 KiB left at its measured low). **Pass:** pool 3 keeps ≥ 64 KiB, pool 4 ≥ 32 KiB,
pool 11 ≥ 16 KiB free beyond NOVA's blocks in every mode (the bootstrap's own margins). **Else:** move the scratch
block or shrink it before going further.

**Step 0 result (2026-12-28): PASS.** `poolscan.py --watch 600` (11,489 samples, `pools/pools_step0_watch.json`), owner
exercised Full HD recording, 4K Photo, mode switching and Wi-Fi on (Post Focus / RAW processing / others not used by the
owner, skipped). Lowest free: pool 3 0x44724 (273.8 KiB, new low, ~15.2 KiB firmware peak), pool 4 0x1e734 (121.8 KiB),
pool 11 0x14390 (80.9 KiB, same as the burst low). After NOVA's blocks (+64 B alignment): 113.5 / 60.2 / 24.6 KiB left
at those peaks vs the bootstrap margins 64 / 32 / 16 KiB. Caveats: the margins count total free bytes; the firmware's
allocations need contiguous blocks, and NOVA's block can split a pool's free space, so pool 11 (24.6 KiB left) is the one
to watch in step 3 (`poolscan.py --watch` with NOVA loaded). Wi-Fi changed the pools little; it may not have been fully
active with USB service mode connected.

### Step 1 — loader install (the only step with brick risk)
The owner runs the installer with the G7 loader (after P3), with **no NOVA files on the card**.
**Pass:** the camera boots and works normally, repeatedly (several power cycles, live view, menu, playback, a short
recording). **If it does not boot:** stock reflash (safety net 4). Do not continue until this is boringly stable.

### Step 2 — bootstrap alone
Card with `GX80LDR.BIN` only (no `NOVAG7.BIN`). **Pass:** camera stock and normal; `G7BOOT.LOG` (after P1) says
"no NOVAG7.BIN" (why 1), nothing allocated. Then a deliberately corrupted `NOVAG7.BIN`: log says checksum refused
(why 8), camera normal.

### Step 3 — stage 1: Live LUT only
Card with `GX80LDR.BIN` + stage-1 `NOVAG7.BIN`. **Pass:** `G7BOOT.LOG` = started, block addresses inside pools 3/4/11;
`NOVA.RUN` = `ready`; in live view the fixed LUT is visibly applied (and not before live view); menu and playback look
normal; a short 4K and FHD recording works; power-cycle twice (warm restart: the bootstrap restores the site).
Read over USB (service mode, read-only, `0x27…`): NOVA's state (`nova_S`, `nova_ip_calls` from `nova_g7.sym` +
block base) and `poolscan.py` (NOVA's blocks visible, firmware peaks unchanged).
**Stop if:** no picture change, a freeze, `NOVA.RUN` stuck at `starting` (next boot will skip: that is expected).

### Step 4 — stage 2: + HUD (display ownership)
**Pass:** the LUT name chip appears on the LCD in live view, disappears in menu / playback / when a firmware message
shows; no flicker or tearing in the camera's own overlays; EVF use does not break anything (the HUD draws on the LCD
planes only; the EVF surface pair is not handled yet). **Stop if:** the screen freezes or the firmware UI flickers.

### Step 5 — stage 3: + key selector
**Button (2026-12-28): hold Fn1 for half a second in plain live view = next LUT**, "LUT off" after the last one. A short
Fn1 press reaches the camera on release. Implemented in `src/fw.c` `g7_lut_key` / `src/feat.c` `feat_lut_next`; passes a
whole-build emulation on the real firmware image. **The owner reports the selector works on the camera** (2026-12-28,
NOVAG7.BIN `de5c118e…`, `NOVA.RUN` = ready) and that the chosen LUT comes back after a restart (leave it on for about
5 s so it is saved), and that LUTs from the card work (2026-12-29). The first start has no LUT selected, so the
chip is empty until the first hold; the choice is then saved in `NOVA.CFG`. Put `.cube` files in `\LUTS` with short names
ending in `.CUB` (8 characters at most): on exFAT cards longer names have no 8.3 alias for the `*.CUB` search.
**Pass:** the chosen button cycles through the LUTs on the card (`\LUTS\*.cube`, `LUTnn.GX3`) and the built-ins; the
chip shows the new name; the button's normal function is unchanged when NOVA is not using it; dials untouched.
No card access while recording (G7 `st_recording` = S2 `+0x2f1` / `+0x7fb`): press the button during a recording,
it must not load a file then.

### Step 6 — soak
An hour of normal use: live view, menu, playback, 4K and FHD recordings, power cycles, card out/in.
`poolscan.py --watch` during it. **Pass:** no hang, no lost recording, pools never below the margins.

## Known limitations of the first G7 build
English only (no language packs); no Photo Style base under card LUTs (pstyle not ported); no touch; no camera-menu
integration; HUD layout fixed (live view, 4:3, LCD); NOVA's own menu is not part of M1/M2.
