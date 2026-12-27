# G7 installer wiring (Phase A) — status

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

### Still remaining before merge into `data/targets.json`
**Camera read or firmware analysis (the `_TBD` fields in the draft):**
- `card_name` — the file name the G7 updater looks for on the SD card (GX80: `GX80_V12.bin`).
- The **battery** gate: the G7 can't read the battery code over USB, so the flow must confirm a full battery with the
  owner before any update (the GX80's automatic `bar_code` check can't run). `decide_usb_high_only` already reports
  `battery_ok = False` when unread; the flow needs the explicit confirmation screen.
- `identity` / `settings` / `areas` / `calibration_ram` — G7 equivalents; mostly `<0x4c0000`, so the flow sources or
  skips them (model already comes from the USB string).
- `recipe_patches` loader-json `path`: the G7 one is under `developer/…`; confirm the installer's path base, or copy
  `loader_g7.json` into `installer/project/loader/` as the GX80 loader JSON is.

## Where this leaves the flash path
The packages are built and verified (A1); the identity anchor the G7 can read (KEY block) has its hashes (A2); and the
installer now **builds G7 packages and classifies a G7 over USB without ever issuing a hanging read** (items 1–2). The
`card_name` + the flow's battery-confirm screen + merging the reviewed draft into `data/targets.json` are what remain
before Step 1 of `HW-TEST-PLAN.md` is runnable — flow wiring and one card value, not crypto or state-detection design.
