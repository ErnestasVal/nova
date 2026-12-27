# fw.c firmware-address map for the G7 — by milestone

Every firmware address `fw.c` hardcodes, classified by what it is and which Live-LUT milestone needs it.
This is the concrete scope of the "port13-equivalent" relocation remaining after the apply mechanism was
mapped. Addresses are GX80 v1.2 (fw.c's native target); the G7 column is filled as each is resolved.

## Legend
- **DONE** — G7 twin confirmed (in `g7_symbols.tsv` / `sdk/g7.h`).
- **ANCHOR** — RAM variable. Resolved statically (see STATE-PORT.md "Resolved"); camera confirmation via `statefind.py`.
- **TODO** — G7 twin not yet found; method noted.
- **CONST** — not a firmware address (magic word / instruction-byte pattern / mask / NOVA RAM scratch); no relocation.

## M0 — headless apply (a fixed LUT, no UI): the minimal first hardware proof
Install the image-engine hook when the camera is safely in live-view; `lut3d_apply_packed` edits the
register image every frame. Needs **only** the hook + the 2 state anchors + cache ops (for the code patch):

| fw.c | role | G7 | status |
|---|---|---|---|
| `0xe6842`/`0xe6844` | image-engine hook site (`p_ip_hook`) | `0xf0812` | **DONE** |
| `0xf7024` | register-image getter | `0xfd610` | **DONE** |
| `0x434250` | icache_invalidate_all (code patch) | `0x40d828` | **DONE** |
| (dcache_clean) | code patch | `0x40d714` | **DONE** |
| `0x01d6dbd4` | `st_ui_app` ==1 shooting screen | `0x01b6d8ec` | **ANCHOR resolved** (static; camera-confirm pending) |
| `0x03c5b1f4` | memmode ==0x18 live-view | `0x0355b18c` ==**0x1a** | **ANCHOR resolved** (static; camera-confirm pending) |
| `0x964408` | `fw_ready` gate: postboot1 swap funnel resident (`0xb5704a40`) | `0x872690` | **DONE** (40/40, same prologue word, unique) |
| `0x01d6dba0` | `st_ui_screen` ==0x1001 (`p_plain_shooting`) | `0x01b6d8bc` | **DONE** (byte-identical predicate G7 `0x2a4c2e`) |

`st_recording`→0, `st_card_present`→1, `st_rtc_get`→no-op (STATE-PORT.md). **M0 is reachable with just the
2 anchors** — no display ownership, no input, no pool lease. All now resolved: wired via `src/g7_state.h`
(`-DNOVA_G7`). This is the test that proves the LUT engine
runs on the G7 before any UI work.

## M1 — HUD readout (show the active LUT name/opacity): display ownership (Tier-3, hardest)
NOVA draws into the firmware's OSD planes and must hold the "present" funnel so the firmware doesn't
overwrite the overlay. This is the high-risk layer flagged in GATE3-SCOPE.md.

| fw.c | role | G7 | status |
|---|---|---|---|
| `0x3dc3058` (+0x2c) | LCD front-buffer struct ptr (`osd_front`) | — | **TODO** (find OSD struct; verify OSD0/OSD1 planes) |
| `0x964408` | UI present funnel site (disp.c `SWAP_SITE`) | `0x872690` | **found** (see M0); disp.c still hardcodes GX80 |
| `0x966d08` | firmware UI present (postboot1) | — | **TODO** |
| `0x002bd114` | UI redraw request (hand-back) | — | **TODO** |

## M2 — selector (Fn button cycles LUTs): key-input hook
| fw.c | role | G7 | status |
|---|---|---|---|
| `0x164f82` (`KEY_SCAN`) | raw key-scan routine | — | **TODO** |
| `0x1651da` (`KEY_SITE`) | key-scan hook site (`bl 0x164f82`) | — | **TODO** (ORIG `ed f1 75 fe`) |
| `0x01fc88bc` (`ST_KS`) | raw key-scan struct (dials) | — | **TODO** (RAM var) |
| `0x182408` | touch hook (holds `0xfe75f1ed`) | — | **TODO** (optional; Fn-only avoids touch) |
| `0x3700f6` | touch poll routine | — | **TODO** (optional) |
| `0x01fc3bcc` (`ST_TOUCH_REC`) | touch record | — | **TODO** (optional, RAM var) |

## Not needed for a LUT_ONLY build (menu-only / can stub)
| fw.c | role | note |
|---|---|---|
| `0x33c68` ref_mpl, `0x2ea1c` pget_mpl, `0x2f244` rel_mpl | firmware memory-pool API | menu-arena lease; LUT_ONLY uses static BSS → skip (`p_arena_free`/lease dead) |
| `0x47d50`, `0x48400` | pool free-size / pool-3 size | constants used only by the lease |
| `0x2da8a6` | `p_file_remove` (fs unlink) | not on the LUT path |
| `0x01d004b4` (+id*0x144) | TCB base for task-priority introspection | `S.task_id` priority; LUT task can run default prio |
| `0x2b6fca` | `memmode_get` | fw.c reads the backing var directly (ANCHOR); G7 twin `0x2ab9c2` gave the var + value |

## CONST — no relocation (for reference, so a future auto-relocator doesn't flag them)
Magic words: `0x41564f4e` "NOVA", `0x544f4f42` "BOOT", `0x4d4f4f44`, `0x47414944` "DIAG", `0x54485244`
"DRHT", `0x46570000`. Thumb patch-byte patterns (detection/ORIG): `0xfe75f1ed`, `0xfed2f7ff`,
`0xb5704a40`, `0xd000f800`, `0x9000f000`. Masks/sentinels: `0xffffffff`, `0xfffffffe`, `0x80000000`,
`0x8000000d`, `0x80000001`, `0x10000000`, `0x08000000`, `0x01000000`, `0x40000000`. NOVA RAM scratch
(loader mailbox, fixed NOVA addresses, not firmware): `0x3f140`, `0x3f180`, `0x3f1c0`.

## Summary
- **M0 (headless apply)**: every address it needs is now resolved (anchors statically, pending a read-only
  camera confirmation with `statefind.py`). This is the recommended first bringup: prove the LUT applies, then build UI.
- **M1 (HUD)** is the hard part (display ownership) — 4 TODO addresses, the Tier-3 risk.
- **M2 (Fn selector)** adds the key-input hook — 2 core TODO addresses (+touch optional).
- The pool/fs/TCB addresses are **not on the LUT path** and are stubbed/skipped in `NOVA_LUT_ONLY`.
