# Can M1 (HUD) and M2 (button selector) be done on the G7? — 2026-12-27

Owner's rule: no M0-only port. Only continue if M1 and M2 are achievable. **Verdict: yes, no blocker found.**
Every firmware code site that M1 and M2 hook is located on the G7 (or has a confirmed trail), most RAM variables
are mapped, and memory is available. What remains is ordinary porting work plus two read-only camera checks.

Method: `fmap.py` (find the enclosing function, fingerprint-match it, map the offset, check the instruction) and
`sitematch.py` (masked bytes around the site, window 4/28). Together they reproduce all 6 known GX80→G7 pairs.

## Memory: pool 3 (see ../loader/MEMMAP.md)
Pool 3 = 289 KiB, one free block of 272.7 KiB; peak use ~12 KiB across live view, menu, playback, video playback,
4K recording and 3 minutes of H-burst. A permanent ~128 KiB block taken at boot fits. NOVA must be relocatable;
the gap-resident bootstrap at `0x3c800` allocates the block and loads it.

## M2 — key input: FOUND
| role | GX80 v1.2 (v1.3) | G7 | evidence |
|---|---|---|---|
| key scan | `0x164f82` (`0x164f7a`) | **`0x2c8c8a`** | only function calling the twins of all three GX80 key-scan helpers (`0x1647f6`→`0x2c8592` 32.8/40, `0x1a6100`→`0x1b1a64` 41/40, `0xbcb26`→`0xbaeca` 41/40) |
| hook site `bl keyscan` | `0x1651da` (`0x1651d2`) | **`0x2c9016`** (`fff738fe`) | its only caller; same `ldr r0,=KS; bl; ldrb r0,[r4,#8]` shape; constant `0x7f08401e`→`0x7f084000` |
| key struct `ST_KS` | `0x01fc88bc` | **`0x01dbe4fc`** | `ldr r0,=0x1dbe5f0; subs r0,#0xf4` at the site |
| touch poll | `0x3700f6` (`0x3701f2`) | `0x2fd114` | both matchers agree, 41/40 |

The G7 key code is different code (it has other buttons and two dials); only its helpers match.

**Key bits: CONFIRMED on the camera** (`keywatch.py`, 2 passes, `../keys/keywatch_buttons.log`). Word `+0x00` = held
keys, **identical to the GX80's `plat.h` K_ bits** except Fn2:
HALF `0x01`, UP `0x08`, DOWN `0x10`, RIGHT `0x20`, LEFT `0x40`, AF/AE `0x400`, DISP `0x800`, MENU `0x1000`,
FN1 `0x80000` (all same); **Q.MENU/Fn2 = `0x20000`** (GX80 `K_FN2` `0x80`). Dials at the same offsets as the GX80:
front `+0x26`, rear `+0x2a` (u16 counters; rear-dial direction flag `+0x60`: 2 = right, 1 = left). Other words:
`+0x44` scan bits, `+0x48` press edge, `+0x50` release edge, `+0x4c` auto-repeat. `+0x1c` toggles periodically
on its own (not a key).

## M1 — display ownership / HUD
### Code sites
| role | GX80 | G7 | how |
|---|---|---|---|
| swap funnel (`SWAP_SITE`) | `0x964408` | **`0x872690`** | 40/40, same prologue word |
| funnel caller (`bl 0x964408`) | `0x972e5a`/`0x972e68` | **`0x869a78`/`0x869a86`** | its only caller, same `push {r3,r4,r5,lr}` |
| UI present | `0x966d08` | **`0x870ce4`** | bytes (fn 27.7/40) |
| present helper | `0x966cf0` | `0x870ccc` | agree |
| frame-begin chain | `0x973d88`, `0x9720e4` | `0x8797f8`, `0x869034` | fn 41/40; agree |
| screen-surface record fn | `0x963f3c` | `0x8721c4` | agree |
| `eglWaitClient` | `0x98b31e` | `0x8b77f2` | agree |
| `0x970f14`, `0x970f78`, `0x97249c`, `0x9721dc` | | `0x867ec4`, `0x867f28`, `0x8693da`, `0x86911a` | agree / bytes |
| touch hit regions | `0xa535f4` | `0x948824` | agree |
| `0x9f4888` | | `0x8fa19c` | agree |
| redraw request | `0x2bd114` (`0x2bd1c0`) | `0x2def60` | agree, 41/40 |
| plane-enable apply | `0x1b83a2` (`0x1b842e`) | `0x1b35a2` | agree |
| `0xd027a` | | `0xd9740` | agree |
| visibility applier `0x2b57ba` (VIS_SITE `0x2b583c` = its `bl 0x1b83a2`) | v1.3 `0x2b58e8` | **`0xd86c0`** (only caller of `0x1b35a2`) | trail found; map lock `0x2b5781`/`0x2b5b21`, `0x2b592a` inside that G7 function |
| D-cache clean+invalidate | `0x434028` | `0x40d600` | sdk/g7.h |
| HUD gates / layout table | `0x9db852`, `0x9e3790`, `0xb50cca` | not yet | cosmetic, later |

### RAM variables (literal loaded by the matched G7 twin of a GX80 function that loads the variable)
| var | GX80 | G7 | votes |
|---|---|---|---|
| LCD screen table `SCRTAB` | `0x03dc3058` | **`0x036c77dc`** | 7/8 |
| TV screen table | `0x03dc3090` | **`0x036c7814`** (same +0x38 spacing) | 2 |
| TV block (`TVSCREEN` = +0x1c) | `0x03c05420` | **`0x0350546c`** (→ `0x03505488`) | 5 |
| funnel block | `0x03c05bf0` | `0x03505b50` | 6 (matches the earlier independent find) |
| `0x3dfc1ac` / `0x3dfce90` | | `0x036e6be0` / `0x036e78c0` (same +0xce4 spacing) | 8 / 4 |
| touch record | `0x03e035f0` | `0x036ed8c0` | 6 |
| register shadow `SHADOW_D`, vis mask cache `0x1d761d8`, `0x3e14000`, `UI_MSG` | | not yet | no direct literal: base+offset; take from the mapped code |
| OSD planes `0x564cd00`/`0x59d0d00` | | not yet | frame buffers; read live via SCRTAB +0x2c → surface record |

**OSD geometry: CONFIRMED on the camera.** LCD screen entry `0x036c77dc`: 720×480 display on a 1024×768 surface.
Surface record `0x036c772c` has the GX80 layout (`+0xe` index, `+0x10`/`+0x14` handles with flag `0x10000000`).
Planes **`0x04f48d00` / `0x05248d00`** (GX80 `0x0564cd00` / `0x059d0d00`), `0x300000` apart, **stride 4096**
(GX80 5120), **720 visible pixels per row** (fill pattern from x = 720 on), pixel format **`0xRRGGBBAA`** as on the
GX80 (a menu background read `0x1a1d20ff`). TV block `+0x1c` = `0xffffffff` (no HDMI), correct. The record holds
a second pair, `0x0599dd00` / `0x05808d00` (720×576 per `0x24002d0`), probably the EVF: NOVA's GX80 HUD never had
to handle that.

**Still open for M1:** register shadow, vis mask cache, UI_MSG, the vis-applier internals, HUD gates.

## Remaining work (no blockers, but real effort)
1. Read-only camera checks: key-struct bits; screen/surface records and OSD planes.
2. Finish the mapping: vis-applier internals, register shadow, vis cache, UI_MSG, HUD gates.
3. G7 build: `hud.c`/`disp.c`/`fw.c` key hook on G7 addresses (as `g7_state.h` did), NOVA built relocatable.
4. Bootstrap: the gap code allocates pool 3 block at boot, loads and relocates NOVA, then starts it.
5. Installer entries, then (owner's go-ahead only) the first flash.
