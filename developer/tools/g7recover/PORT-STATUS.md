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
- **Gate 1 (AES key): DONE.** Verified on 18/18 partitions.
- **Gate 2 (ECDSA): DONE.** The `0x9c` write op was confirmed on the camera; the signing math transfers.
- **Gate 3 (the port): DONE for M1/M2.** Live LUTs, the LUT name and the button work on the owner's camera.

## Where it stands (2027-01-02)
| piece | status | where |
|---|---|---|
| Loader in the firmware | works on the owner's camera | `loader/`, `INSTALL-G7.md`, `G7-INSTALL-FLOW.md` |
| Starter: loads NOVA into the program tail at `0x7a3000`, in the boot thread | works on the camera | `boot/g7boot.c`, `BOOTSTRAP-DEBUG.md` |
| Live LUT (stage 1) | works on the camera | `port/LUT-ENGINE.md` |
| LUT name on the screen (stage 2, M1) | works on the camera | `SESSION-2026-12-28-STAGE2.md` |
| Hold Fn1 for the next LUT, card `.cube` files, saved choice (stage 3, M2) | works on the camera | `HW-TEST-PLAN.md` step 5 |
| Soak test (step 6) | **not done** | `HW-TEST-PLAN.md` |
| Going back to Panasonic's firmware | **not tested; the guided steps don't suit the G7** | see "Open items" |
| G7 build | builds on Linux and Windows, all offline checks pass | `developer/build_g7.sh` |

The port is **vibecoded**: written by AI, directed and tested by the owner on one DMC-G7. The dated session and planning
files record what was believed at the time. Where they disagree with this page, this page is right.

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
| block | where |
|---|---|
| starter (`GX80LDR.BIN`, 1,038 B in the current build) | the static gap at `0x3c800`, below the loader blob at `0x3f000` |
| hook veneers, 32 × 8 B | `0x3ef00` |
| NOVA main (177,296 B), `.far` (53,632 B), `.farscratch` (57,600 B), one after the other | the free program tail, `0x7a3000` up to `0x820000` at most |

An earlier design put NOVA in the firmware's memory pools 3, 4 and 11. It was dropped because the firmware's file functions
only work in the boot thread, before the pools can be relied on (`BOOTSTRAP-DEBUG.md`). `build_g7.sh` still prints the
pool numbers; they now only act as size limits.

## Open items
1. **Soak test** (`HW-TEST-PLAN.md` step 6).
2. **Remove NOVA on the G7.** `flow.uninstall()` uses the GX80 order, with USB connected when the camera should ask to
   update. The G7 only asks with USB unplugged, so it needs its own sequence like `flash_g7()`, and then a test.
3. **Installer's closing message.** It points to `G7BOOT.LOG`, which the redesigned starter no longer writes.
4. Not ported: the 4K / bitrate addresses in `feat.c`, and everything listed below.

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
