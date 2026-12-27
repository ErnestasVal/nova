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
| **M0 headless apply** (fixed LUT, no UI) | applies LUT every frame | hook ✓ + cache ✓ + **2 RAM anchors** | **one anchor-pair away** |
| **M1 HUD readout** (show LUT name) | OSD overlay | display ownership | 4 TODO (hardest): OSD buf `0x3dc3058`, present funnel `0x964408`/`0x966d08`, redraw `0x002bd114` |
| **M2 Fn selector** (button cycles LUTs) | key input | key hook | 2 TODO: `0x164f82` KEY_SCAN, `0x1651da` KEY_SITE |

Pool/fs/TCB addresses are off the LUT path → stubbed in `NOVA_LUT_ONLY`.

## The 2 M0 anchors (current blocker)
RAM **variables** (not code → not signature-matchable; `match_gx80.py` can't find them):
- `st_ui_app` = `*(u32*)0x01d6dbd4` → ==1 on shooting screen (GX80 v1.2)
- memmode = `*(u32*)0x03c5b1f4` → ==0x18 in live-view (GX80 v1.2)

LUT-only stubs: `st_recording`→0, `st_card_present`→1, `st_rtc_get`→no-op; exposure HUD row is dead
(`ui.c` calls `p_state_text` only with `what=5`). Full reasoning: `port/STATE-PORT.md`.

## NEXT STEP — resolve M0 (camera, read-only, can't brick)
Camera in service mode (combo DISPLAY+AF/AE LOCK+RIGHT at power-on; USB `04da:2370`):
```
cd developer/tools/g7recover
python3 statefind.py --snapshot liveview --out g7_state_live.bin   # on live-view shooting screen
python3 statefind.py --snapshot menu     --out g7_state_menu.bin   # in the main menu/playback
python3 statefind.py --resolve g7_state_live.bin g7_state_menu.bin
```
Reports u32 addresses that are `1`/`0x18` in live-view and differ in menu. If none, widen `--windows`
(G7 may shift the region). Then write `g7_state.h` with the 2 anchors → M0 buildable.

Alternative (no hardware): grind M1 display-ownership addresses — hardest, structure pointers that
resist matching.

## Still outstanding beyond M0
- `fw.c` M1/M2 addresses (above)
- `load_addr` unresolved — only program tail `0x7a2ef4..0x820000` (~500 KiB) confirmed safe
  (`loader/MEMMAP.md`). `LUT_ONLY=1` build = 291 KiB file (fits); ~536 KiB incl. BSS (~36 KiB over,
  from the 138 KiB `band` buffer — needs shrink). See `SLIM-BUILD.md`.
- First flash: brick-risk — needs `load_addr` + installer G7 entries in `targets.json` + **explicit user go-ahead**.

## Key files
- toolkit: `developer/tools/g7recover/` — `statefind.py`, `ramdump.py`, `match_gx80.py`, `write_probe.py`, `keyfind.py`, `fwdecrypt.py`
- port docs: `port/FW-ADDR-MAP.md`, `port/STATE-PORT.md`, `port/LUT-ENGINE.md`, `port/g7_symbols.tsv`, `port/g7dis.py`
- build: `developer/sdk/g7.h`, `g7_fwid.h`; `developer/build.sh` (`LUT_ONLY=1` branch); `src/fw.c` includes `gx80_state.h` (line 6 — add `#ifdef NOVA_G7 → g7_state.h` when the anchors land)
- loader/memory: `loader/MEMMAP.md`, `SLIM-BUILD.md`, `GATE3-SCOPE.md`

All work committed on `g7-port`.
