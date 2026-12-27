# G7 install flow — card staging (done) + the install() adaptation (to finalize at Step 1)

Covers P-b: how NOVA gets on the card for each test step, and how the guided installer must differ for the G7.

## Card staging — `g7card.py` ✅ DONE
The flashed SD-loader reads `a:\GX80LDR.BIN` (the bootstrap), which reads `a:\NOVAG7.BIN` (NOVA). `g7card.py` stages
exactly what each `HW-TEST-PLAN.md` step needs, with the installer's card-safety (temp→fsync→rename→dir-fsync, then
read back and verify SHA-256; a card is recognised by its DCIM folder). Existing NOVA files are moved to
`NOVA-removed/<time>/`, never deleted.

| step | command | card state |
|---|---|---|
| 1 (loader install) | `g7card.py clean <card>` | **no NOVA files** → any failure boots stock |
| 2 (bootstrap alone) | `g7card.py bootstrap <card>` | `GX80LDR.BIN` only → `G7BOOT.LOG` "why 1" |
| 2 (corrupt file) | `g7card.py corrupt <card>` | `GX80LDR.BIN` + a byte-flipped `NOVAG7.BIN` → "why 8" |
| 3 / 4 / 5 | `g7card.py stage1\|stage2\|stage3 <card>` | bootstrap + that stage's `NOVAG7.BIN` |

Binaries come from `developer/out/g7/stage<n>/` (`STAGE=n sh build_g7.sh`). Tested offline against a fake card
(write + read-back verify, clean/bootstrap/corrupt/stage modes). This is all the owner needs to drive Steps 1–6.

## The install() adaptation — WHY it isn't wired blind
The guided GX80 `install()` leans on USB reads the G7 **cannot do** (service reads below `0x4c0000` hang):

| install() step | reads | on the G7 |
|---|---|---|
| `backup()` | calibration RAM `0x49000` | **hangs** (low) — must be skipped (`skip_backup` exists) |
| `flash()` post-update verify (update 2) | `state == "installed"` via hook/ldr blocks | **unreadable** → false failure |
| final cold-start check | `state == "installed"` + `loader_ok` (`0x3f100`) | **unreadable** → false failure |
| final card step | auto-stages NOVA from `data/nova/` | not wanted (Step 1 = loader only) |

What **does** work on the G7, all verified in analysis (confirm live at Step 1):
- the RAM-key write (`0x622846`, **above** the read line) and its guard reads of the KEY block (`0x622800`, readable);
- the pre-update `stock`/`keyed` checks from the KEY block;
- card preparation and the card-side loader test (`G7BOOT.LOG`).

So update 1 (key) verifies fine over USB (`stock`→`keyed`), but **update 2 (loader6) leaves the KEY block `custom`,
so USB still reads `keyed`, not `installed`** — the loader is confirmed card-side (`G7BOOT.LOG`), not over USB.

## The G7 install path (spec for `install_g7()`, dispatched for `read_mode == "usb_high_only"`)
Keep the GX80 `install()` untouched; add a sibling for the G7 that reuses `prepare_card`, the RAM-key machinery and
the screens, with G7-appropriate verification:

1. Connect; KEY-block check must read `stock`.
2. **Skip `backup()`** (calibration unreadable) — say so.
3. **Update 1 (key):** prepare card with the `key` package, write the RAM key, guide the flash, verify the KEY block
   is now `custom` (`keyed`).
4. **Update 2 (loader6):** prepare card with `loader6`, guide the flash, verify the KEY block is still `custom`. Do
   **not** require `installed`.
5. **Loader verification (card-side, replaces the USB `loader_ok`):** `g7card.py bootstrap`, boot the camera, read
   `a:\G7BOOT.LOG` — "why 1" (loader ran, found no NOVA) confirms the loader works.
6. **Done — loader installed. Do NOT auto-stage NOVA** (the owner stages per test stage with `g7card.py`).

### Why finalize this at Step 1, not now
Every checkpoint above is a *live-read* decision: that the mid-flow KEY-block reads actually return over USB during the
flash sequence, that update 2 leaves the KEY block `custom`, that the RAM-key guard readback behaves. These can only be
confirmed on the camera, and getting a flash-flow verification wrong is the one place that turns a recoverable test
into a reported-failure-after-a-good-flash (or worse). The spec is fixed; implement it against the first live run.

### Interim (if the owner wants to flash before `install_g7()` exists)
The firmware flash itself is done by the camera's own updater. The owner can flash the G7 with the existing RAM-key +
card machinery (the `key` then `loader6` packages are built and verified), and treat **`G7BOOT.LOG` as the source of
truth** for "did the loader install", ignoring any USB "final check failed" the GX80 tail prints (the flash succeeded;
the USB verify just can't see a G7's loader state). Then stage NOVA with `g7card.py` and proceed to Steps 3–5.
