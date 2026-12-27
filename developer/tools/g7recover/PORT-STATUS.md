# G7 NOVA Port — Status & Continuation

Session handoff for the NOVA → Lumix DMC-G7 port. Pick up from here. Branch **`g7-port`**.
What happened in the last session and why: **`SESSION-2026-12-27.md`**.

## Project
Porting **NOVA** (open-source firmware mod for Lumix GX80/GX85/GX7MkII) to the **Lumix DMC-G7** (firmware 2.2).
The owner's priority is **Live LUTs**. Scope of the first G7 release:
- **M1:** the HUD shows the active LUT's name
- **M2:** a button cycles through LUTs

Rule set by the owner: no M0-only port; continue only because M1 and M2 were shown to be achievable.

## Gates
- **Gate 1 (AES key): DONE.** G7 key `2d4d53908b679072590d59c3b758c680`, verified on 18/18 partitions
  (gitignored `decrypted_g7/KEY.txt`).
- **Gate 2 (ECDSA): DONE.** The `0x9c` write op was confirmed on the camera; the signing math transfers.
- **Gate 3 (the port): code complete for M1/M2, verified offline. Hardware testing not started.**

## Where it stands (2026-12-28)
| piece | status | where |
|---|---|---|
| RAM anchors (UI app/screen, memmode `0x1a`) | camera-confirmed | `src/g7_state.h`, `port/STATE-PORT.md` |
| Live-LUT engine (hook, getter, register layout) | verified instruction-for-instruction | `port/LUT-ENGINE.md` |
| M1 display + M2 key addresses | all mapped; key bits + OSD geometry camera-confirmed | `src/g7_addr.h`, `port/M1M2-FEASIBILITY.md` |
| G7 build | builds; GX80-address scan clean; fits pools 3/4/11 | `developer/build_g7.sh`, `port/G7-BUILD-PLAN.md` |
| Relocation | proven byte-identical against real links | `port/mkreloc.py`, `port/verify_reloc.py` |
| Bootstrap ("starter") at `0x3c800` | emulated: 6 scenarios pass | `boot/g7boot.c`, `boot/emu_g7boot.py` |
| Memory (pool budgets) | step 0 PASS: 113.5 / 60.2 / 24.6 KiB left vs margins 64 / 32 / 16 | `loader/MEMMAP.md`, `pools/` |
| Loader definition | `loader/loader_g7.json`: `0x3c800`, read limit `0x2800` | `loader/` |
| Installer wiring (P3) + loader install | **not done: the owner's steps** | `developer/INSTALLER.md` |
| Hardware steps 1–6 | not started; each needs the owner's go-ahead | `HW-TEST-PLAN.md` |

**GX80 builds:** both release builds (full and `LUT_ONLY=1`) are byte-identical to before the port. All G7 values
live in G7-only files (`src/g7_addr.h`, `src/g7_state.h`, `tools/g7recover/`), which port13/mkv13 skips.

## Build
```
cd developer && STAGE=3 sh build_g7.sh     # 1 = Live LUT only, 2 = + HUD, 3 = + key selector (full)
```
Output: `out/g7/stage<n>/GX80LDR.BIN` (the starter, for the loader) and `out/g7/stage<n>/NOVAG7.BIN` (NOVA).

The script stops at the first failure. Checks, in order:
1. GX80-address scan
2. pool budgets
3. relocation, plus its proof (relink at three realistic pool addresses)
4. starter scan
5. starter emulation (needs `pip install --user unicorn`)

## Memory layout on the G7
| block | size | home |
|---|---|---|
| starter | 2,080 B | the static gap at `0x3c800` (below the loader blob at `0x3f000`) |
| hook veneers | 32 × 8 B | `0x3ef00` |
| NOVA main | 164 KiB | µITRON pool 3 |
| `.far` buffers | 61.6 KiB | pool 4 |
| `.farscratch` (band / `.cube` scratch) | 56.3 KiB | pool 11 |

Not usable for NOVA: the program tail, the `0x55000` gap, and fixed RAM regions in general. See `loader/MEMMAP.md`.

## Next steps
1. **Owner:** P3, wire `loader/loader_g7.json` into the installer. Confirm the stock-firmware reflash
   (`G7___V22.bin`) works.
2. **Owner, with go-ahead:** HW step 1, the loader install with no NOVA files on the card. This is the only step with
   brick risk.
3. **Steps 2–6** (`HW-TEST-PLAN.md`):
   - starter alone, then a corrupted file
   - stage 1 Live LUT
   - stage 2 HUD
   - stage 3 key selector
   - soak test

   Watch pool 11 with NOVA loaded (`poolscan.py --watch`).

## Known limits of the first G7 build
- English only
- no Photo Style base under card LUTs (pstyle not ported)
- no touch
- no camera-menu integration
- HUD layout fixed (live view, 4:3, LCD only; the EVF surface isn't handled)
- NOVA's own menu isn't included

## Camera access notes
- **Service mode:** hold DISPLAY + AF/AE LOCK + RIGHT at power-on; USB `04da:2370`.
- **Reads below `0x4c0000` can hang the service dispatcher.** Nothing is written; a battery pull with USB unplugged
  clears it, and the USB device number changes after a real power cycle.
- **Readable:** `0x1b…`, `0x27…`–`0x28…` (pools), `0x35…`–`0x36…`, OSD planes.

## Key files
- **Toolkit** (`developer/tools/g7recover/`):
  - `statefind.py`
  - `poolscan.py`
  - `keywatch.py`
  - `ramdump.py`
  - `match_gx80.py`
  - `port/` (matchers, scan, assets, relocation)
  - `boot/` (starter + emulation)
  - `m0/` (sizing prototype)
- **Port docs:**
  - `port/G7-BUILD-PLAN.md`
  - `port/M1M2-FEASIBILITY.md`
  - `port/STATE-PORT.md`
  - `port/LUT-ENGINE.md`
  - `port/FW-ADDR-MAP.md` (pre-session address ladder, superseded by `g7_addr.h`)
  - `loader/MEMMAP.md`
  - `HW-TEST-PLAN.md`
- **Sources:**
  - `developer/src/g7_addr.h`
  - `src/g7_state.h`
  - `src/g7_stubs.c`
  - `developer/sdk/g7.h`
  - `sdk/g7_fwid.h`
  - `sdk_g7/gx80.h`
  - `nova_g7.ld`
