# G7 state port — what the Live-LUT path still needs from firmware RAM

The Live-LUT **apply** mechanism is mapped at the address level (see `LUT-ENGINE.md`): hook site
`0xf0812`, register getter `0xfd610`, register layout confirmed. This note covers the one remaining
category between "mapped" and "buildable+flashable": the firmware **state** `fw.c` reads, and how much
of it a Live-LUT (`NOVA_LUT_ONLY`) build actually needs.

## The whole state surface is small, and most of it is dead in a LUT build

Only `fw.c` includes `gx80_state.h`, and it uses 17 `st_*` references. Classified:

| group | symbols | needs a G7 address? | reached in LUT_ONLY? |
|---|---|---|---|
| **hook-safety gate** | `st_ui_app`, memmode `0x03c5b1f4`==`0x18` | **yes — 2 RAM anchors** | **yes** (`fw.c:440`, `:287`) |
| recording flag | `st_recording` (ST_S2+0x3d1/+0x8f7) | yes, but **stubbable to 0** | yes, non-critical |
| housekeeping | `st_card_present` | stub to 1 | yes, non-critical |
| exposure row | `st_mode`, `st_tv_apex256`, `st_av_apex256`, `st_ec_thirds`, `st_shots_left`, `st_rec_seconds`, `st_battery_bars` | no (dead output) | **no** — `p_state_text` cases 0–4 are only called with `what=5` |
| formatters / tables | `st_fmt_*`, `st_putu`, `st_tv_tab`, `st_iso_tab`, `st_round256`, `st_udiv10` | no (address-free, pure) | compile-only |
| clock | `st_rtc_get` (calls fw `0x2b7ec8`) | **stub to no-op** | yes, but output discarded (`fw.c:350` drops `hh`/`mm`) |

`p_state_text` is called only from `ui.c` (`:69`, `:292`) with `what=5` (clock), and that case reads the
RTC into locals it immediately `(void)`-casts and then writes an empty string. So the entire exposure
row — and every exposure accessor behind it — is dead weight the linker keeps only because it lives in
the same function; its *values* never execute. The formatters and tables are pure (no firmware
addresses) and port unchanged.

**Net: a first Live-LUT bringup needs exactly 2 correct firmware addresses of state** —
`st_ui_app` and the memmode variable — with `st_recording`→0, `st_card_present`→1, `st_rtc_get`→no-op.

## Why these 2 can't be found by static matching

```
st_ui_app() == *(u32*)0x01d6dbd4   -> 1 on the shooting screen      [GX80 v1.2]
memmode     == *(u32*)0x03c5b1f4   -> 0x18 in live-view rec mode    [GX80 v1.2]
```

These are RAM **variables**, not code. `match_gx80.py` fingerprints *functions*; it cannot relocate a
data address. `memmode_get` (GX80 v1.2 `0x2b6fca`, v1.3 `0x2b7076`) does not even read the variable
directly — it delegates through `0x2f827e` → `0x1830e6`, and the backing `0x03c5b1f4` is read several
levels down. On the GX80 these addresses were originally obtained by **RAM-dump inspection across
camera states** (`gx80_state.h` header: "Static analysis + RAM dumps"). The G7 twins need the same.

## How to resolve them (next hardware session) — `statefind.py`

`tools/g7recover/statefind.py` does exactly this, read-only (opcode `0x5c`, never the `0x9c` write):

```
# camera in service mode, on the plain live-view shooting screen:
python3 statefind.py --snapshot liveview --out g7_state_live.bin
# enter the main menu (or playback):
python3 statefind.py --snapshot menu     --out g7_state_menu.bin
# diff (no camera needed):
python3 statefind.py --resolve g7_state_live.bin g7_state_menu.bin
```

It scans the RAM windows where the GX80 keeps this state (UI `0x01d6xxxx`, settings `0x01f5–0x01f6xxxx`,
memmode `0x03c5xxxx`) and reports the u32 addresses that are `1`/`0x18` in live-view and differ in the
menu. If the G7 shifts the region and no candidate appears, widen `--windows`; a third state (playback)
narrows a noisy list. Everything is read-only — RAM is lost at power-off, so it cannot brick the camera.

Once resolved, `g7_state.h` is trivial: the two anchors as macros, `st_recording`→0,
`st_card_present`→1, `st_rtc_get`→no-op, exposure accessors→0, and the pure formatters copied verbatim.

## Where this sits in the full port

Resolving the 2 anchors makes the **state** layer of a LUT build correct. It is **not** the last step to
a flashable image. Still outstanding, independent of this:

1. **`fw.c`'s other ~30 inline GX80 addresses** (image-engine hook already done: `0xf0812`/`0xfd610`;
   plus pools `0x33c68`/`0x2ea1c`/`0x2f244`, boot funnel `0x964408`, touch `0x182408`, kernel entries —
   many already in `sdk/g7.h`). A real G7 build needs the **port13-equivalent relocation** (an `mkv13.py`
   for the G7) that rewrites and re-verifies every firmware address against `decrypted_g7`, or the
   equivalent done by hand for the LUT subset.
2. **`load_addr`** still unresolved (only the 500 KiB program tail `0x7a2ef4..0x820000` is confirmed
   safe; see `loader/MEMMAP.md`).
3. **First flash** — brick risk; needs `load_addr` final + installer G7 entries + explicit user go-ahead.

So: static analysis has taken the port as far as it cleanly goes. The next *de-risking* step that is
safe and not hardware-gated is the fw.c address relocation (1); the next step that **is** hardware-gated
but safe (read-only) is resolving the 2 state anchors with `statefind.py`.

## Resolved (2026-12-27): static analysis, not RAM diffing

The first `statefind.py` run (GX80 windows) gave nothing usable. The `0x01f5…` and `0x03c5…` windows read
back **all zero in both states**, and the two `0x01d6…` "st_ui_app" hits were records in a log
(`{1, seq, 0x1770, 0, 0x1f9, 0, tick}`), not a variable. The G7 puts this state elsewhere. Static matching
against GX80 v1.3 (same RAM addresses as v1.2) found it:

| anchor | GX80 | G7 | evidence |
|---|---|---|---|
| `st_ui_app` (==1) | `0x01d6dbd4` | **`0x01b6d8ec`** | UI-app record base `0x01d6dbd0`→`0x01b6d8e8`. All 5 record functions match 41/41 (GX80 `0x233f10…0x23437a` → G7 `0x22a14c…0x22a5b2`). Getter G7 `0x22a652` = GX80 `0x23441a` (`ldr r0,=base; ldr r0,[r0,#4]; bx lr`). App clamp `<0xda`→`<0xd5`. |
| `st_ui_screen` (==0x1001) | `0x01d6dba0` | **`0x01b6d8bc`** | Predicate G7 `0x2a4c2e` has the same bytes as GX80 `0x2b433e`. |
| memmode | `0x03c5b1f4` ==`0x18` | **`0x0355b18c` ==`0x1a`** | `memmode_get` G7 `0x2ab9c2` (41/41 with GX80 `0x2b7076`) returns **0x1a** on its live-view shortcut, else `b.w 0x8288be` = postboot1 (@`0x820000`) +`0x88be`: `ldr r0,=0x355b1a8; subs #0x20; ldr [r0,#4]`, the same shape as GX80 pb1 `0x92a360`, unique in G7 pb1. Every `memmode_get` caller's constants shift the same way (`0x1b/0x31`→`0x1e/0x36`). |
| `fw_ready` pb1 gate | `0x964408` | **`0x872690`** | Swap funnel, 40/40, same prologue word `0xb5704a40` (unique). Its RAM block shifts by the same −`0x700000` as memmode. |

Wired in `src/g7_state.h` (included by `fw.c` under `-DNOVA_G7`, with `ST_MEMMODE_ADDR/LIVE` and
`ST_PB1_FUNNEL`). `feat.c`'s card-write gate uses the G7 `st_ui_app` too. GX80 release builds (full +
LUT_ONLY) are byte-identical before and after.

**Camera confirmation (read-only, ~1 min):** `statefind.py` now defaults to the G7 windows and checks these
predictions directly. Take the live-view and menu snapshots as before, then `--resolve`. It prints
CONFIRMED/MISMATCH per anchor.

**Still GX80-only in the LUT_ONLY tree:** `hud.c`/`disp.c` hardcode `UI_APP`/`UI_SCREEN`/`SWAP_SITE` along
with their M1 display addresses (OSD planes, register shadow, screen table). They are ported with M1, not
here.
