# G7 M1/M2 build — design and work plan (2026-12-27)

Goal: a G7 NOVA with Live LUT + HUD readout (M1) + button LUT selector (M2), built with `-DNOVA_G7 -DNOVA_FW=22`,
tested on hardware step by step afterwards. The GX80 builds must stay byte-identical (checked after every step).

## Rules
- All G7 values live in `src/g7_addr.h` / `src/g7_state.h` (on mkv13's skip list). Shared files keep their GX80
  literals; under `NOVA_G7` they take the G7 names instead.
- Anything that patches firmware at a GX80 address and is not ported is **compiled out** on the G7, not just left unused.

## Memory layout on the G7 (differs from the GX80)
| GX80 | G7 |
|---|---|
| NOVA linked at `0x80c000`, loaded by the SD loader | **bootstrap** in the gap `0x3c800..0x3f000` (loaded by the SD loader) allocates a block from µITRON pool 3 (`pget_mpl` `0x2e724`), loads NOVA.BIN into it and relocates it (NOVA linked at 0, relocation table appended) |
| FAR region `0x7dd300..0x800000` | FAR = plain BSS inside NOVA's block (`plat.h`) |
| warm-restart journal at `0x90a800` (+ `unhook_tab.inc`) | **off**: `0x90a800` is G7 postboot1 code. The bootstrap instead restores the known G7 hook sites to their original bytes on every boot (static table, `g7_addr.h`) before loading NOVA |
| PC mailbox `0x3f140..0x3f1c0` | same (inside the statically validated gap, after the loader status at `0x3f100`) |
| firmware identity `fwid.h` | `sdk/g7_fwid.h` (4 G7 bl.w words, returns 22) |

## Branch reach: veneers in the gap
Every hook replaces a firmware `bl`/`b.w` with a branch to a NOVA trampoline. Thumb-2 `bl`/`b.w` reach ±16 MiB, but
NOVA's pool-3 block is at ~`0x27e…` (~40 MiB) while the sites are at `0xd8xxx`…`0x8726xx`. On the G7 each site
branches to a **veneer** in the gap (`G7_VENEER_BASE` `0x3ef00..0x3f000`, 32 × 8 bytes, within reach of every site):
`ldr.w pc, [pc, #0]; .word target|1`. It leaves `lr` untouched, so trampolines see the firmware's return address
as before (disp.c's `site_of` depends on it). `p_hook_target(dst)` returns `dst` on the GX80 and a filled veneer on the
G7 (D-cache cleaned, I-cache invalidated before the site is patched). The bootstrap must end below `0x3ef00`.

## Size and pool budget (2026-12-27, after shrinking)
Shrunk from 530,896 B to three blocks, each against the pools' lowest free space measured live (loader/MEMMAP.md):
| block | size | pool | lowest free measured | left at that low |
|---|---|---|---|---|
| main (text, data, small BSS) | 166,672 B | 3 | 0x452b8 (276.7 KiB) | ~107 KiB |
| `.far` (E, spr_chip, cube_cache, FAR tables) | 63,040 B | 4 | 0x1e70c (121.8 KiB) | ~60 KiB |
| `.farscratch` (band = .cube scratch) | 57,600 B | 11 | 0x14398 (80.9 KiB) | ~25 KiB (tightest: watch in HW tests) |
How: fonts subset to F_XS/F_SM (mkassets_g7.py, blob 134,272 -> 13,403 B; i18n_glyph off: English only), band 48 -> 20
rows (57,600 B >= CUBE_WORK_SIZE + 2,560), stack 24 -> 16 KiB (GX80 deepest seen: 7.3 KiB), big buffers to `.far`
(G7_FAR) / `.farscratch` (FAR_SCRATCH) sections at virtual bases 0x40000000 / 0x50000000. **The bootstrap must zero-fill
both far blocks** (E, spr_chip, cube_cache were BSS on the GX80). build_g7.sh fails if a block exceeds its budget.

## Steps
1. DONE `g7_addr.h` (all addresses + evidence), `disp.c`, `hud.c` (settings-free layout).
2. DONE `fw.c` + `tramp.S` + `plat.h`: G7 addresses (ip hook, key hook, KS, TCB, pools, fs, redraw, OSD), touch hook off,
   journal/unhook off, `g7_fwid.h`, K_FN2 = `0x20000`, FAR = BSS.
3. DONE `feat.c`: compile out the non-LUT firmware patches (29:59, 4K/bitrate, ALC, LED, …) under `NOVA_G7`.
4. DONE (and shrunk, see above) as `build_g7.sh` (separate from build.sh; GX80 outputs unchanged), with `nova_g7.ld` and the safety scan
   `g7scan.py` (fails on any GX80-only constant: it caught GX80 fs_seek in p_fseek, the journal in nj_note, and the
   i18n language arena that ran from NOVA's end to 0x90a800 — on the G7 that would overwrite firmware pool memory;
   G7 = English only). Status: links, scan clean, **530,896 bytes incl. BSS — must shrink to fit pool 3**:
   - `band` 138 KiB (menu render band; also the .cube scratch) -> a CUBE_WORK_SIZE (53.7 KiB) scratch, after checking
     ovl.c's sprite use of it
   - `asset_blob` 134 KiB (~20 fonts) -> regenerate assets for the G7 with only the HUD fonts
   - `nova_stack` 24 KiB, `spr_chip` 20 KiB, `E` 15 KiB -> size for M1/M2
   Target: <= 0x30000 (192 KiB), leaving ~80 KiB of pool 3 above the measured ~12 KiB peak.
   Original wording of step 4: `build.sh G7=1`: module list = LUT_ONLY minus native/pstyle (stubbed), `-DNOVA_G7 -DNOVA_FW=22`, `SDK=sdk_g7`
   (`gx80.h` shim over `g7.h`), outputs to `out/g7/`; refuses to produce anything that still contains a GX80-only
   hook address (a scan of the binary for the GX80 site words).
5. DONE Relocatable link (now: -mno-movt, so every NOVA address is an R_ARM_ABS32 word; `mkreloc.py` -> NOVAG7.BIN
   (48-byte header, image, 1,024 word offsets, checksum), refusing unknown types and branches out of main;
   `verify_reloc.py` relinks at three realistic pool addresses: byte-identical. Link order fixed to C locale.)
   Original note: (`-fropi`/`-frwpi` is not available for this code; instead: link at 0, keep `--emit-relocs`, a
   tool turns the R_ARM_ABS32 relocations into a compact table appended to the image).
6. DONE (not yet run anywhere) `tools/g7recover/boot/g7boot.c` -> GX80LDR.BIN 1,382 B, _end 0x3d9d0: restores only
   sites that branch into the veneer area, clears veneers, starts a task; the task checks the header, requires each
   pool's largest free block to keep a margin (64/32/16 KiB), allocates (+64, 64-aligned), loads, relocates, verifies the
   checksum, zero-fills BSS + far blocks, cleans caches, calls NOVA's entry; any failure releases the blocks.
   Status in g7boot_st (USB-readable). EMULATED (`boot/emu_g7boot.py`, Unicorn, run by build_g7.sh): normal boot
   (main block == real link at the allocated addresses, BSS + far blocks zeroed, entry called once), warm restart
   (5 sites restored, foreign branch kept, veneers cleared), corrupted file (checksum refusal, blocks released),
   pool without margin (refused before loading), missing file (nothing allocated): 20/20 PASS.
   Original note: Bootstrap (gap code): restore sites → `pget_mpl(3, size)` → read `NOVA.BIN` → apply relocations → clean D-cache,
   invalidate I-cache → call NOVA's entry.
7. Hardware tests, step by step, only with the owner's go-ahead.
