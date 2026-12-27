# Ghidra pass — find `fs_open` + the file-API cluster on the G7

Hand-rolled byte scanners couldn't anchor `fs_open` because this firmware reaches many strings
indirectly (pointer-in-`.data`, then `ldr`), which a linear scan can't follow. Ghidra's
auto-analysis resolves those cross-references, so this pass does the heavy lifting and emits a
draft `sdk/g7.h`.

## What it does
`run_ghidra.sh` imports `decrypted_g7/program.plaintext.bin` into a throwaway Ghidra project at
**image base `0x20000`**, processor **`ARM:LE:32:v7`** (ARMv7-A — the firmware uses CP15, not
Cortex-M), auto-analyzes, then runs `find_platform_syms.py`, which:
1. Re-labels the already-confirmed cache/IRQ routines (`0x40d714`, `0x40d828`, …) as a sanity anchor.
2. Finds every defined **path-like string**, follows its references (including one level of
   pointer indirection) to the **functions that use it**, and tallies the functions each of those
   calls — `fs_open` is the one called from many file-handling sites.
3. Picks the tight **cluster** of 3–6 co-called functions within `0x240` bytes (the file-API
   module), sorts by address, and maps them to `fs_open, fs_close, fs_read, fs_write, fs_seek`
   (the GX80's address order).
4. Writes `out/g7.h` and `out/findings.txt`.

## Run it
```bash
GHIDRA_HOME=/opt/ghidra_12.2_PUBLIC ./run_ghidra.sh
```
Install Ghidra from https://ghidra-sre.org first. **12.2 is recommended** (it's the version the
Panasonic-firmware RE community uses for these ARMv7 images); 11.x also works. Notes:
- **12.x needs JDK 21** (11.x needed JDK 17). Set `JAVA_HOME` to a JDK 21 if Ghidra can't find one.
- 12.x runs this `.py` script under **PyGhidra (CPython 3)**, bundled and default — no Jython needed.
  The script is written Python-3-safe, so it runs unchanged on both 11.x (Jython) and 12.x (PyGhidra).
- The headless options (`-loader BinaryLoader -loader-baseAddr 0x20000 -processor ARM:LE:32:v7`) are
  the same across 11.x/12.x.

Run from `developer/tools/g7recover/ghidra`. Analysis of the 8 MB image takes a few minutes; if
`analyzeHeadless` is on your PATH you can omit `GHIDRA_HOME`. Outputs: `out/g7.h`, `out/findings.txt`.

## Verify the output (don't trust blindly)
The fs mapping is a **heuristic** — confirm each before use:
- Open the project in the Ghidra GUI (import the same way, or drop `-deleteProject` from the script
  and reopen the project dir it prints), go to each `fs_*` address, and check the decompiler:
  `fs_open` opens a ~0x20-byte handle from a path+mode and returns 0/error; `fs_read`/`fs_write`
  take `(handle, buf, len)`; `fs_close(handle)`.
- Cross-check call counts in `findings.txt`: `fs_open`/`fs_close` are called ~once per file op,
  `fs_read`/`fs_write` more often.
- Sanity: the cache/IRQ anchors must all label `ok`. If they show `MISSING`, auto-analysis didn't
  reach that ARM region — rerun with Ghidra's "Aggressive Instruction Finder" (Analysis options)
  enabled, or disassemble those addresses as ARM in the GUI first.

## Still TODO after this pass (kernel group, no string anchors)
`os_sleep_ms`, `acre_tsk`, `sys_ticks`, `get_pri`, `chg_pri`, `indicator_set`. Approach in the GUI:
`sys_ticks` reads a hardware timer register and returns it; `acre_tsk` takes a `T_CTSK` struct and
is called once from the task-startup code; `indicator_set` toggles a GPIO/LED. Label them, then
extend `FS_ORDER`/`emit_g7h` in `find_platform_syms.py` to emit them too.

The paired tools `../port/calls.py` (BL call-tally) and `../port/g7dis.py` cross-check Ghidra's
findings from outside the GUI.
