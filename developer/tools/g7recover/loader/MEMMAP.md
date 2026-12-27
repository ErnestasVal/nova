# G7 RAM map (from live service-mode dumps, 04da:2370) — Tier-2 memory-map notes

Captured on the owner's DMC-G7 in service mode (`ramdump.py`). Legend: `free` = a 1 KiB probe was all
`0x00` or all `0xFF`; `used` = real code/data (entropy noted). **A service-mode probe reading `free`
does NOT prove the region stays free during live-view / recording / playback — it may be a heap arena
that is simply empty right now.** Treat everything below as candidates to be confirmed across operational
states, not final.

## Key finding — the GX80 load address does NOT work on the G7
NOVA loads its ~1.1 MB payload at `load_addr`. The GX80 uses `0x800000`. On the G7:
- `0x800000 .. 0x820000` = **free** (the program image's own 0xFF tail), but only **128 KiB**.
- `0x820000` onward = **live firmware data** (strings `"LOAD"`, `\LUMIXUP`, `\HEL…`, real code).

So `load_addr = 0x800000` with `max_len = 0x100000` would **overwrite live firmware → brick/crash**.
The G7 `load_addr` must be a different, validated free region. (This is exactly why the loader is flashed
only after this check.)

## Free regions found (1 MB sweep, then 256 KiB fine-probe)
| region | size (contiguous free) | fill | notes |
|---|---|---|---|
| program tail `0x7a2ef4..0x820000` | ~500 KiB | 0xFF | definitely-safe (program's own unused image), but too small for NOVA's ~1.1 MB |
| **`0x1db0000..0x22b0000`** | **~5 MB** | 0x00 | largest clean block — best `load_addr` candidate |
| `0xf20000..0x1220000` | ~3 MB | 0x00/0xFF | second candidate |
| `0x3600000`, `0x3800000..0x3e00000`, `0x4000000` | scattered | 0x00 | more free, unmapped-vs-reserved unclear |

Used/owned at 1 MB granularity: `0x820000..0xef0000`, `0x1300000..0x1cf0000`, `0x2300000..0x3500000`,
`0x3700000`, `0x3f00000` (heaps/engines; GX80 had analogous pools at `0x02e2baa0` and an R1 arena at
`0x0c400000`).

## Before choosing a final `load_addr` (brick-risk)
1. Re-dump the candidate region **while the camera is in live view, recording, and playback** (not just
   service mode) and confirm it stays free — a heap that is empty in service mode can fill during use.
2. Prefer a region that is a *reserved gap*, not a currently-empty heap. Cross-referencing the GX80's
   validated choices (program tail + the specific arenas it used) against the G7 is the right method.
3. Also place NOVA's `FAR`/scratch (GX80: `0x7dd300..0x800000` tail + pools) in confirmed-safe G7 RAM.

`build_loader.py` therefore **requires** an explicit `--load-addr`; it will not bake in a guess.
