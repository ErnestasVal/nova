# G7 NOVA Port — Status & Continuation

Session handoff for the NOVA → Lumix DMC-G7 port. Pick up from here.

## Project
Porting **NOVA** (open-source firmware mod for Lumix GX80/GX85/GX7MkII) to the **Lumix DMC-G7**.
Branch **`g7-port`**. User's priority feature = **Live LUTs** (Real-Time LUTs).

## Gates
- **Gate 1 (AES key): DONE** — G7 key `2d4d53908b679072590d59c3b758c680`, from camera RAM `0x798a48`,
  verified 18/18 partitions. (gitignored `decrypted_g7/KEY.txt`)
- **Gate 2 (ECDSA): DONE** — `0x9c` write op confirmed on camera; verify pubkey at G7 RAM `0x622846`
  (prog `0x602846`); signing math transfers (`installer/project/gx80_sign.py` unchanged).
- **Gate 3 (the port): in progress** — platform SDK done, Live-LUT apply mechanism mapped, last pieces scoped.

## Live-LUT apply mechanism: MAPPED
- image-engine hook site: GX80 `0xe6842` → **G7 `0xf0812`** (8/8 context; ORIG bytes `0cf0fdfe`)
- register getter: GX80 `0xf7024` → **G7 `0xfd610`** (unique prologue)
- register layout (WB gains +0x10/+0x2e/+0x44/+0x4c) matches → `lut3d.c`/`lutc.c` transfer unchanged
- Platform SDK `sdk/g7.h`: fs, kernel, cache, acre_tsk, icache/dcache confirmed (`port/g7_symbols.tsv`)

## Milestone ladder (see `port/FW-ADDR-MAP.md`)
Every firmware address `fw.c` hardcodes, classified DONE / ANCHOR / TODO / CONST:

| Milestone | Does | Needs | Status |
|---|---|---|---|
| **M0 headless apply** (fixed LUT, no UI) | applies LUT every frame | hook ✓ + cache ✓ + 2 RAM anchors ✓ + pb1 gate ✓ | **addresses complete** (anchors: camera-confirm pending) |
| **M1 HUD readout** (show LUT name) | OSD overlay | display ownership | 3 TODO (hardest): OSD buf `0x3dc3058`, present `0x966d08`, redraw `0x002bd114` (swap funnel `0x964408`→G7 `0x872690` found) |
| **M2 Fn selector** (button cycles LUTs) | key input | key hook | 2 TODO: `0x164f82` KEY_SCAN, `0x1651da` KEY_SITE |

Pool/fs/TCB addresses are off the LUT path → stubbed in `NOVA_LUT_ONLY`.

## M0 anchors: RESOLVED statically (2026-12-27)
The first snapshot pair (GX80 windows) found nothing usable: those G7 windows read back all zero, and the
`0x01d6…` hits were records in a log. Static matching against GX80 v1.3 found the G7 addresses (evidence in
`port/STATE-PORT.md` "Resolved"):

| | GX80 | G7 |
|---|---|---|
| `st_ui_app` ==1 | `0x01d6dbd4` | **`0x01b6d8ec`** |
| `st_ui_screen` ==0x1001 | `0x01d6dba0` | **`0x01b6d8bc`** |
| memmode live-view | `0x03c5b1f4` ==0x18 | **`0x0355b18c` ==0x1a** (value differs!) |
| `fw_ready` pb1 funnel | `0x964408` | **`0x872690`** |

Wired: `developer/src/g7_state.h`, included by `fw.c` under `-DNOVA_G7` (`ST_MEMMODE_ADDR/LIVE`,
`ST_PB1_FUNNEL`). `feat.c`'s card-write gate is switched too. `gx80_state.h` sections 1–5 are behind
`ST_NO_GX80_ADDRS`. GX80 release builds (full + LUT_ONLY) are byte-identical; `fw.c`/`feat.c` compile clean
with `-DNOVA_G7`. LUT-only stubs: `st_recording`→0, `st_card_present`→1, `st_rtc_get`→zero, exposure→0,
touch→an empty record.

## G7 M1/M2 BUILD: READY FOR HARDWARE PRE-WORK (2026-12-27)
`developer/build_g7.sh` builds and checks everything (scan, budgets, relocation proof, bootstrap emulation 20/20) and
writes the card files `out/g7/GX80LDR.BIN` + `out/g7/NOVAG7.BIN`. Design: `port/G7-BUILD-PLAN.md`. Next:
**`HW-TEST-PLAN.md`** (pre-work P1 bootstrap card log, P2 stage switch, P3 installer entries; then steps 0-6, each only
with the owner's go-ahead).

## M1/M2 FEASIBILITY: GO (2026-12-27), see `port/M1M2-FEASIBILITY.md`
Owner's rule: only continue if M1 (HUD) and M2 (button selector) are achievable. No blocker found:
- M2: key scan `0x2c8c8a`, hook site `0x2c9016`, key struct `0x01dbe4fc` (G7 key code differs; found via its helpers).
- M1: swap funnel `0x872690` and its caller `0x869a86`, present `0x870ce4`, redraw `0x2def60`, plane-enable
  `0x1b35a2` and the visibility applier near `0xd86c0`, plus ~10 more sites; RAM: SCRTAB `0x036c77dc`, TV block
  `0x0350546c`, touch record `0x036ed8c0`, …
- Memory: pool 3 (one 272.7 KiB free block, peak use ~12 KiB) → permanent ~128 KiB block via a gap bootstrap.
- Camera-confirmed: key bits = GX80's except Fn2 (`0x20000`), dials at the same offsets; OSD planes
  `0x04f48d00`/`0x05248d00`, 1024×768, stride 4096, 720 visible, `0xRRGGBBAA`, plus a second (EVF?) pair.
- Open: a few RAM vars (shadow, vis cache, UI_MSG), the vis-applier internals, HUD gates.

## 2026-12-27 camera session results
- **Anchors CONFIRMED on the camera** (live-view screen): `0x01b6d8ec`=1, `0x01b6d8bc`=0x1001,
  `0x0355b18c`=0x1a (`g7_state_live2.bin`, untracked).
- **LUT register layout VERIFIED statically** (no longer inferred): getter `0xfd610` and hook site
  `0xf0812` are instruction-identical; LUT-section writers GX80 `0xe6194`/`0xe6082` → G7 `0xf0164`/`0xf0052`
  have 0 differing instructions, all immediates the same (sub-lattices `0x200…0xa70`, signature `+0xb70`);
  section base `#0x14e4` is used at the same 5 sites; image stride `0x843` words. `lut3d.c` transfers unchanged.
- **Load region for M0 found statically: `0x3c800` (moved from 0x3d000; own stack, LUT flags 0x07) in the gap `0x3c518..0x3f000`** (next to the loader blob,
  same layout as the GX80's proven loader area; not written at startup, nothing points into it). The headless M0
  prototype (`m0/`) ends at `0x3e868` (1.9 KiB spare); `loader_g7.json` regenerated for `0x3c800` with a
  `0x2800` read limit. M1/M2 do not fit there: pools are fixed and fully assigned, and the kernel heap is 4 KiB.
  Next is a live measurement of pool free space across modes (see MEMMAP.md "A bigger home"). Static validation only: this area can't be read in service mode. Details: `loader/MEMMAP.md`.
- - **BLOCKER (confirmed): the program tail is REJECTED as load_addr** (live contents aren't the image; its reads hang at some times and not others: `loader/MEMMAP.md`). No validated G7 load region exists.
- (earlier note) **the program tail is not proven safe.** In live view `0x7a2000..0x820000` reads all `0x00`
  (the image and the earlier service-mode probe show `0xFF`), so the firmware writes it after boot. No
  `load_addr` is validated. See `loader/MEMMAP.md` (2026-12-27 section).

## NEXT STEP — confirm on camera (read-only, can't brick), then the G7 SDK wiring (anchor check DONE)
Service mode (DISPLAY+AF/AE LOCK+RIGHT at power-on; USB `04da:2370`). `statefind.py` now defaults to the G7
windows and checks the predictions:
```
cd developer/tools/g7recover
python3 statefind.py --snapshot liveview --out g7_state_live2.bin   # live-view shooting screen
python3 statefind.py --snapshot menu     --out g7_state_menu2.bin   # main menu
python3 statefind.py --resolve g7_state_live2.bin g7_state_menu2.bin
```
Expect three CONFIRMED lines. After that, the build: `-DNOVA_G7` has no `build.sh` switch yet, because
`fw.c` includes `gx80.h` by name and the rest of fw.c's addresses still need porting (see below). A G7
image built today would still carry GX80 hook addresses and **must not be flashed**.

## Still outstanding beyond M0
- `fw.c` M1/M2 addresses (above); `hud.c`/`disp.c` still hardcode GX80 `UI_APP`/`UI_SCREEN`/`SWAP_SITE` (port with M1)
- G7 build switch: SDK as a drop-in for `gx80.h` + fw.c hook site `0xe6842`→`0xf0812`, getter `0xf7024`→`0xfd610`
- `load_addr` unresolved — only program tail `0x7a2ef4..0x820000` (~500 KiB) confirmed safe
  (`loader/MEMMAP.md`). `LUT_ONLY=1` build = 291 KiB file (fits); ~536 KiB incl. BSS (~36 KiB over,
  from the 138 KiB `band` buffer — needs shrink). See `SLIM-BUILD.md`.
- First flash: brick-risk — needs `load_addr` + installer G7 entries in `targets.json` + **explicit user go-ahead**.

## Key files
- toolkit: `developer/tools/g7recover/` — `statefind.py`, `ramdump.py`, `match_gx80.py`, `write_probe.py`, `keyfind.py`, `fwdecrypt.py`
- port docs: `port/FW-ADDR-MAP.md`, `port/STATE-PORT.md`, `port/LUT-ENGINE.md`, `port/g7_symbols.tsv`, `port/g7dis.py`
- build: `developer/sdk/g7.h`, `g7_fwid.h`; `developer/build.sh` (`LUT_ONLY=1` branch); `src/fw.c` picks `g7_state.h` / `gx80_state.h` by `NOVA_G7`
- loader/memory: `loader/MEMMAP.md`, `SLIM-BUILD.md`, `GATE3-SCOPE.md`

All work committed on `g7-port`.
