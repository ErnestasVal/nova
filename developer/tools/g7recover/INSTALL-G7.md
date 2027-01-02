# G7 installer wiring (Phase A) — status

> **Update:** this was written during the port. The loader has since been installed on the owner's camera, and the starter no
> longer writes `G7BOOT.LOG`. Current state: [PORT-STATUS.md](PORT-STATUS.md). User guide:
> [Installing on a G7](../../../docs/g7-installation.md).

> **LIVE-RAM CORRECTION (2026-12-28, camera read-only).** The first live check — reading the KEY block before any
> flash — caught a wrong assumption: the high **`.data`** regions do **not** map flat `image_offset + 0x20000`. The
> verify pubkey is live at RAM **`0x622bc6`**, not the `0x622846` that image offset `0x602846 + 0x20000` predicted
> (a `+0x380` shift; the AES key shifts a different `+0x3a8`, so the map is region-dependent). The pubkey value is the
> expected `42dbf49a…` and is **unique** in readable RAM, so the camera is stock and `0x622bc6` is unambiguously the
> verifier's key. Fixes applied: the KEY fingerprint is now the **64 pubkey bytes at `0x622bc6`** (official
> `c429ec79…`, custom = sha256(project pubkey) `76d1a6ba…`), and `ram_key.key_addr = 0x622bc6`. **The packages are
> unchanged and still correct** — they patch *image offset* `0x602846`, which loads to `0x622bc6`. `.text`/code maps
> flat (which is why the loader hook at `0x2ae51e` validated); only the high `.data` fingerprints were affected, and
> of those only KEY is USB-readable/used. Remaining unknown, resolved safely at update 1: that the verifier *reads*
> `0x622bc6` (uniqueness strongly implies it); if it read elsewhere, the stock updater would simply reject the
> project-signed package — a failed update, not a brick.


Phase A prepares the flash path so the staged hardware test (`HW-TEST-PLAN.md`) can begin. It writes nothing to
any camera. Everything here is offline except where noted.

## A1 — the three G7 update packages ✅ DONE
`mkpackages_g7.py` builds `identical` / `key` / `loader6` from `G7___V22.bin` + the recovered content key, reusing the
installer's own codec/rebuilder/signer, and verifies each (signature under the project key, UPD re-parse, header bump,
outer CRC, and every recipe patch confirmed in the decrypted program). All three: **verify OK.**

```
python3 developer/tools/g7recover/mkpackages_g7.py --out <dir>
```
| package | result state | SHA-256 |
|---|---|---|
| `identical` | stock (Remove NOVA) | `20109ef7db15774ce48bddb62f5f98fd243b1f8ca5c1634c5efa8958ecaf173e` |
| `key` | keyed (update 1) | `3b5c5c16897154a2146acdcfd7af71a5761bd1e207573dcba5bb957d023fad28` |
| `loader6` | installed (update 2) | `2ec7cd7281c7ceea235b43b1bb61acd73fa4861c272492c63a014ab142b0ae2a` |

Recipe: project pubkey at program `0x602846`; loader blob at `0x3f000`, hook at `0x2ae51e` (`fff767fc`→`90f56ffd`),
`loader/loader_g7.json`. Header `2.20→2.21` at `0x1c` and the signed copy `0x2bc`. The 73 MB files are gitignored
(rebuilt locally from the owner's own official file, like the GX80 packages). `installer/gx80inst/rebuild.py` was
parameterized for a per-body key/model (GX80 defaults unchanged — full installer test suite shows no regression).

## A2 — identity block hashes ✅ DONE (offline)
Computed from `decrypted_g7` (official) and the recipe patches (custom/loader), in `g7_target_draft.json → blocks`.
Sanity checks pass (stock pubkey `42dbf49a…`, hook `fff767fc`, `0x3f000` all-`0xFF` with a hash byte-identical to the
GX80's, version word `0x0220`).

**USB read constraint (important).** G7 service-mode reads **below `0x4c0000` hang** the dispatcher. Of the identity
blocks, only **KEY (`0x622800`) is USB-readable**; HOOK (`0x2ae400`), LDR (`0x3f000`) and VERSION (`0xa0000`) are not,
and `version_word_addr 0xa0002` is below the line too. So the hashes for those three can be computed but not read back
from a live G7 — they are documentation, not a live state check.

## A3 — the G7 target entry ⚠ DRAFTED, not wired in
`g7_target_draft.json` holds the full entry with every offline-derivable field (now including `usb_product`,
`read_mode`, `content_key`, `model_code`). It is kept **separate** from `installer/data/targets.json` on purpose: the
production installer must not act on an incomplete entry.

### Item 1 — per-body content key / model code ✅ DONE
`package._content_key()` / `package._model_code()` read `content_key` / `model_code` from the profile and pass them to
`rebuild.rebuild(key=, model=)` (already parameterized) and the package `MODEL_CODE` check. GX80 profiles carry
neither field, so they keep the GX80 defaults — byte-identical. (Tested: `test_g7_target.TestItem1KeyModelThreading`.)

### Item 2 — state detection under the read constraint ✅ DONE
A body whose service dispatcher hangs on reads below `0x4c0000` declares `read_mode: "usb_high_only"` and a
`usb_product` string, and each block carries `usb_readable`. Then:
- **`camera.collect_facts`** → `collect_facts_usb_high_only`: reads the USB strings and **only** blocks marked
  `usb_readable` (the KEY block at `0x622800`). It issues **no read below `0x4c0000`** — no version word, settings,
  battery, samples or loader-status reads (a test asserts every read is `≥0x4c0000`). The version comes from the
  profile; the model from the USB product string.
- **`targets.decide`** → `decide_usb_high_only`: identifies the model from the USB product string, classifies
  `stock`/`keyed`/`unknown` from the KEY block (official vs custom), and does **not** assert battery-OK or firmware
  integrity it cannot read. `installed` is **not** claimed from USB (the hook/ldr blocks are unreadable); it is
  confirmed card-side by the SD-loader test (`G7BOOT.LOG` / the loader-status cell) in the flow's loader step.
- `Targets.profile_by_usb_product()` selects the G7 profile without the (unreadable) version word; `validate()` now
  allows the `usb_readable` block flag. GX80 profiles match no product, so their flow is byte-identical.

Tests: `installer/tests/test_g7_target.py` (7 tests) — draft is valid & mergeable, GX80 untouched, collect_facts reads
only the key block, wrong product refused, state stock/keyed/unknown, battery not asserted. Full installer suite: no
new failures.

### Item (card_name) — the SD-card update filename ✅ DONE
The camera builds the update filename from a 5-char model field at program `0x52f30`: GX80 holds `GX80_` there
(→ `GX80_` + `V13` + `.bin` = `GX80_V13.bin`), and the G7 holds **`G7___`** at the identical offset (→ `G7___` +
`V22` + `.bin` = **`G7___V22.bin`**) — which is exactly Panasonic's own download name for the G7. `card_name` in the
draft is set to `G7___V22.bin`.

### Item (battery screen) — explicit confirmation when unreadable ✅ DONE
`flow.Flow._confirm_battery_if_unreadable(d)` is called at each update gate. On a `read_mode: usb_high_only` body it
shows a warn screen (or asks, in the text flow) and marks the battery OK only on an explicit "fully charged"
confirmation, else stops `EXIT_REFUSED`. It is a **no-op on the GX80**, so the automatic `bar_code` check right after
it is unchanged. The facts strip shows "not readable" instead of "not full" for such a body. (Tested:
`test_g7_target.TestG7BatteryConfirm`.)

### Loader path + merge into `data/targets.json` ✅ DONE
- `loader_g7.json` copied to `installer/project/loader/loader_g7.json` (the installer's bundled tree; `repo_root` is
  `installer/project`), and the `loader6` recipe path set to `loader/loader_g7.json` — same convention as the GX80.
- The clean G7 profile (`id: g7-v2.2`, `version_word 0x0220`) is **merged into `installer/data/targets.json`**
  (annotations dropped; `usb_product` / `read_mode` / `content_key` / `model_code` / `blocks.*.usb_readable` kept).
  `Targets.validate()` passes; `test_core` now expects the three profiles.
- **End-to-end verified:** `python -m gx80inst package --rebuild --all --firmware g7-v2.2 --official G7___V22.bin`
  → **Self-test PASSED, every rebuild bit-identical** to the A1 SHA-256. So the installer's own builder (profile
  key/model, the loader recipe, header bump, project signing) reproduces the exact packages — the whole pipeline is
  self-consistent.

### Optional, not blocking
- `identity` / `settings` / `areas` / `calibration_ram` G7 addresses are left out: the G7 decide/collect paths don't
  read them (model comes from the USB string). Add them only if a later step wants them (e.g. the calibration backup).

## Where this leaves the flash path
The installer now **recognises, classifies, and builds for the DMC-G7 end-to-end, offline, with no camera read below
`0x4c0000`** — packages (A1), readable identity anchor (A2), per-body key/model (item 1), USB-constrained state
detection (item 2), card filename, battery-confirm screen, and the reviewed merge into `data/targets.json`, with the
installer's own rebuild self-test confirming the packages bit-identical.

## Hardware-test staging (P-a / P-b)
- **Stage binaries built** (`STAGE=1|2|3 sh build_g7.sh`): `out/g7/stage{1,2,3}/GX80LDR.BIN` + `NOVAG7.BIN`.
- **`g7card.py`** stages the SD card for each test step (clean / bootstrap / corrupt / stage1-3) with the installer's
  card-safety; `clean` gives the "no NOVA files" card for Step 1. Tested offline against a fake card.
- The guided `install()` needs a G7 sibling (`install_g7`) — its `backup()` / update-2 / final-check steps read below
  `0x4c0000`. The full spec is in **`G7-INSTALL-FLOW.md`**, to implement and validate against the first live run; the
  firmware flash itself works today via the RAM-key + card machinery, with `G7BOOT.LOG` as the loader-state truth.

The next step is **Step 1 of `HW-TEST-PLAN.md`** — the loader install (the brick-risk step; the owner's physical
go-ahead; recoverable via the confirmed stock reflash).
