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
`g7_target_draft.json` holds the full entry with every offline-derivable field. It is kept **separate** from
`installer/data/targets.json` on purpose: the production installer must not act on an incomplete entry. Before it is
merged, these remain:

**Installer code (small, additive):**
- `package.build_package` / `verify_package`: take the content key + model code from the profile (a per-firmware
  `content_key` / `model_code` field) and pass them to `rebuild.rebuild(key=, model=)` (already parameterized) and to
  the `MODEL_CODE` check. GX80 keeps its defaults.
- `recipe_patches`: the loader-json `path` is repo-relative; the G7 one lives under `developer/…` — confirm the path
  base, or copy `loader_g7.json` into `installer/project/loader/` as the GX80 one is.

**Design — state detection under the read constraint (the real open item):**
- `targets.decide()` on the G7 can read only the **KEY block** (and other `≥0x4c0000` regions) over USB. It can tell
  `stock`/`keyed` from the key block (official vs custom hash), but **not** `installed` from the hook/ldr/version
  blocks the GX80 uses. Decide how the G7 flow confirms the loader is installed (e.g. the post-update SD-loader test
  writing `G7BOOT.LOG`/the loader-status cell, rather than a RAM block hash), and how it reads the camera's version
  when `0xa0002` is unreadable.

**Values still needed (camera read or firmware analysis):**
- `card_name` — the file name the G7 updater looks for on the SD card (GX80: `GX80_V12.bin`).
- `identity` / `battery` / `settings` / `areas` / `calibration_ram` addresses — G7 equivalents; several are likely
  `<0x4c0000` and thus not USB-readable, so the flow may skip or source them differently.

## Where this leaves the flash path
The packages are built and verified; the camera-identifying anchor the G7 flow can actually use (the KEY block) has
its official/custom hashes. What stands between here and "run the installer for the G7" is the small installer-code
threading plus the state-detection design above — not more crypto or package work. Those, then a review, then merge
`g7_target_draft.json` into `data/targets.json`, and Step 1 of `HW-TEST-PLAN.md` becomes runnable.
