# G7 install flow — card staging (done) + the install() adaptation (to finalize at Step 1)

> **Update:** this was written during the port. The loader has since been installed on the owner's camera, and the starter no
> longer writes `G7BOOT.LOG`. Current state: [PORT-STATUS.md](PORT-STATUS.md). User guide:
> [Installing on a G7](../../../docs/g7-installation.md).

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

## The G7 install path — `install_g7()` ✅ IMPLEMENTED (dispatched for `read_mode == "usb_high_only"`)
`flow.Flow.install_g7()` is a sibling of `install()` (dispatched right after the first connect/check), reusing
`prepare_card`, `flash()` and the RAM-key builtin, with G7-appropriate verification. The GX80 `install()` is untouched
(`flash()` gained one defaulted `verify_state` param; `ram_key_apply_builtin` now honours the block's `len`). What it
does:

1. Connect; KEY-block check must read `stock`.
2. **Skip `backup()`** (calibration unreadable) — say so.
3. **Update 1 (key):** prepare card with the `key` package, write the RAM key, guide the flash, verify the KEY block
   is now `custom` (`keyed`).
4. **Update 2 (loader6):** prepare card with `loader6`, guide the flash, verify the KEY block is still `custom`. Do
   **not** require `installed`.
5. **Loader verification (card-side, replaces the USB `loader_ok`):** `g7card.py bootstrap`, boot the camera, read
   `a:\G7BOOT.LOG` — "why 1" (loader ran, found no NOVA) confirms the loader works.
6. **Done — loader installed. Do NOT auto-stage NOVA** (the owner stages per test stage with `g7card.py`).

### G7 flash choreography (confirmed on the camera 2026-12-28)
The G7's service USB (`04da:2370`, for the RAM key) and the on-screen update question are **mutually exclusive**:
plugged in → USB channel, no update question; unplugged → update question (in both normal and service mode). So the
GX80 order (PLAYBACK first, USB stays plugged through update 1) does **not** work. Confirmed live, read-only + a
reversible RAM write (no flash):
- The RAM-key write (`0x9c` × 32 halfwords) to `0x622bc6` works and verifies `official → custom` (installer's own
  `ram_key_apply_builtin`).
- **The RAM key SURVIVES** unplug → PLAYBACK → the update question → No → replug (the block was still `custom`). A
  battery pull restores `official`; the stock key was also written back cleanly to confirm the reverse write.

So **update 1 on the G7 is: write the key (service mode, USB) → unplug USB → PLAYBACK → Yes → flash** — the verifier
reads the surviving RAM key. `flash_g7()` implements exactly this order (key before unplug before PLAYBACK), unlike the
GX80 `flash()`. Each update's pre-check and post-check re-enter service mode to read the KEY block; after a flash the
camera restarts to normal boot, so the post-check asks for the service-mode combo again.

### Validation status
- **Logic: tested offline** — `test_g7_target.TestInstallG7DryRun` runs `install()` with a G7 sim in dry-run and
  confirms it dispatches to `install_g7`, skips the calibration backup, does the right updates, and finishes with the
  card-side note (no auto-NOVA). The full installer suite shows no regression.
- **Read-only half: validate live when reconnected** — that `collect_facts` + `decide` classify the real G7 as `stock`
  via the corrected KEY block at `0x622bc6` (the official hash is already the live value, computed from the camera dump).
- **Write/flash half: at the first flash (Step 1), owner-gated** — the one live-read assumption left is that the
  mid-flow KEY-block reads return during the flash sequence and that update 2 leaves the KEY block `custom`. If either
  differs, `install_g7` stops with a clear message (a failed update, not a brick). The firmware flash itself is the
  camera's own updater, as on the GX80.
