# G7 bootstrap — hardware debugging log and the fs-context finding

> **Update:** this was written during the port. The loader has since been installed on the owner's camera, and the starter no
> longer writes `G7BOOT.LOG`. Current state: [PORT-STATUS.md](PORT-STATUS.md). User guide:
> [Installing on a G7](../../../docs/g7-installation.md).

First real hardware test of `g7boot` (the SD-loader bootstrap). The loader install (gate 3) worked; the bootstrap
crashed. Debugged it on the camera with `DIAG=1 sh build_g7.sh` (staged-marker diagnostic builds of `GX80LDR.BIN`,
iterated on the card only — no reflashing). Each test: build → `g7card.py` to the card → boot → read markers.

## What was isolated (in order)
| test | result | conclusion |
|---|---|---|
| full `g7boot` with a bootstrap-only card | reset, no log | crashes before writing the log |
| staged markers, fs immediately | `D0OPEN.TXT` present, **0 bytes** | `fs_open` works; **`fs_write` faults** |
| wait for live view, then write | `WAITED.TXT` **0 bytes** | not a timing issue — `fs_write` faults regardless |
| null task (no fs, no LED) | **boots normally** | the bootstrap task itself is harmless |
| LED only (`indicator_set`) | boots normally (no visible lamp at id 0) | `indicator_set` doesn't fault |
| LED + `fs_read` in the task | reset | **`fs_read` faults in the task too** |
| **`fs_read` in `g7boot_entry` (boot thread)** | **`SR_MAGIC.TXT` appeared** | **`fs_read` WORKS in the boot thread**, header read + magic OK |

## The finding
The firmware's `fs_read`/`fs_write` work only in the **boot-thread context** — the context the SD loader runs in when
it `fs_read`s `GX80LDR.BIN`, and the context `g7boot_entry` is called in. They **fault when called from the separate
µITRON task** `g7boot` creates (`acre_tsk`). `fs_open`-create is the exception — it works in the task (that's how the
marker files are written). The low-level writer (`0x2b05c0`) indexes a file-descriptor table at `0x1b20090` via
`0x11b444`; that subsystem evidently needs the boot thread / its mutex, which an arbitrary task doesn't hold.

So `g7boot`'s design — create a task, wait for live view, then do all the fs + load there — is wrong for the G7. The
fs work must happen **synchronously in `g7boot_entry`** (the boot thread).

## The tension, and the way out
- **fs** needs the boot thread (early, synchronous).
- **pools** (`pget_mpl` for NOVA's blocks) most likely need the camera booted (later) — doing them early may fault.

These conflict, so the clean fix is to **not use pools**: load the slim `NOVA_LUT_ONLY` image **into the confirmed-free
program tail `0x7a2ef4..0x820000` (~500 KiB)**, synchronously in `g7boot_entry` via `fs_read` (which works there), then
relocate and call NOVA's entry (which creates NOVA's own task that waits for live view before hooking). No pools, no
task-context fs. This needs the band buffer shrunk so `LUT_ONLY` fits the 500 KiB tail (it was ~36 KiB over, all the
138 KiB render band — see `SLIM-BUILD.md`).

Open item seen in passing: with the diagnostic bootstrap the camera still reset ~1.5 s after boot even when the read
succeeded; likely the idle task at priority 150 or holding the card open — to re-check once the real synchronous
loader (which hands off to NOVA and doesn't linger) is built.

## Next steps
1. Shrink the render band so `LUT_ONLY` (file + BSS) fits `0x7a2ef4..0x820000`.
2. Rewrite `g7boot` to load NOVA into the program tail **synchronously in `g7boot_entry`** (fs_read works there),
   relocate, call NOVA's entry, return — no task for the fs/load, no pools.
3. Confirm the program tail is writable at the boot-thread hook point (a quick boot-thread marker test).
4. Then NOVA brings up its own task (Live-LUT), with `fs` available in the normal runtime (where `fs_write` works, so
   `NOVA.RUN` and card LUTs are fine).

`DIAG=1` and `boot_task_diag` / `try_sync_read` in `boot/g7boot.c` are kept as the debugging harness for this.
