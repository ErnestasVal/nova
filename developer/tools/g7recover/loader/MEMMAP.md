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

## Static allocator analysis (no camera) — both free candidates are UNSAFE

Classified the service-mode "free" regions by searching the decrypted firmware for config references
(a reserved gap is sparsely referenced; a buffer/heap has its base in `{base,size}` config). Calibrated
against the GX80's *known-working* load region `0x800000` (5329 refs/MB) so "referenced" alone isn't the
test.

Result — **neither free region is a reserved gap:**
- **cand1 `0x1db0000`** overlaps configured image/DMA buffers: `0x1e00000` appears with size entries
  `0x600000` (6 MB) and `0x100000` (1 MB), and `0x1d00000` is a 49-entry pointer table (a buffer base).
  It probes `0x00` only because those buffers are empty in service mode; they fill during live-view /
  recording. **REJECT.**
- **cand2 `0xf20000`** is heavily referenced config memory (53858 refs/MB, 1203 aligned constants).
  **REJECT.**

**The only region confirmed safe is the program's own free tail `0x7a2ef4..0x820000` (~500 KiB)** — but
that is smaller than NOVA's ~565 KiB loaded image (and far smaller than its ~1.1 MB image+BSS). So:
the G7's RAM is more fully used than the GX80's — there is no obvious ≥1 MB reserved gap. Resolving the
load address needs one of: (a) a **slim G7 NOVA** that fits the program tail; (b) a finer hunt for a
small reserved gap plus **live dumps taken at successive boot stages** (service-mode snapshots cannot
prove a region stays free under operation); or (c) splitting NOVA's load (code in the tail, BSS in a
separately-validated spot). `build_loader.py` now rejects `0x800000`, `0x1db0000`, and `0xf20000`.

## 2026-12-27: the program tail is NOT proven safe (live read contradicts the service-mode probe)
A read-only dump of `0x7a2000..0x820000`, taken with the camera on its live-view screen (UI anchors at their
live-view values), reads **entirely `0x00`**. The firmware image has `0xFF` there, and the earlier
service-mode probe recorded `0xFF`. So after boot the firmware **writes** the whole tail. It could be a
one-time clear early in boot, or a heap or buffer arena that comes into use later. Both look the same in a
single dump. No firmware code references the boundaries (`0x7a2ef4`, `0x81ffff`); `0x820000` appears only in
two data tables (`0x621d10`, `0x720cf0`, likely region descriptors). Until we know *when* the clear happens
relative to the loader hook (`0x2ae51e`), the tail cannot be called safe either.

Consequence: **no G7 `load_addr` is validated.** Placing NOVA in the tail is safe only if the clear finishes
before the loader runs and nothing reuses the region later.

How to tell (read-only):
1. Compare an early-boot read with a live-view read. The service-mode `0xFF` probe vs today's `0x00` already
   suggests the write happens after service-mode entry.
2. Re-dump during recording and playback. If it stays all `0x00`, an untouched cleared BSS is more likely
   than an active heap.
3. Static: find the firmware routine that zero-fills this range (a memset or clear loop over
   `0x7a2ef4..0x820000`) and the boot stage that calls it.

### What clears the tail? (static + live, 2026-12-27, unresolved, see the alias test)
- **Overlay loader:** `0x150f54` loads overlay `idx` from the table at `0x621d0c` (`{flash off, RAM base, size}`)
  straight to its run address via `0x2c3322`: postboot1 `0x820000`/`0x3a0000`, postboot2 `0xbc0000`/`0x660000`,
  postboot3/4/5 `0x1220000`/`0x1240000`/`0x1260000`. postboot2's self-pointers confirm a `0xbc0000` link base
  (36,921 vs 1,044 for `0x4c0000`). No firmware literal or movw/movt names the tail bounds.
- **Live dump `0x700000..0x820000`:** RAM is **postboot2's bytes laid out from `0x4c0000`** (77% byte match;
  `0x7a2000+` all zero). It is *not* the program image (≤10% match at `0x4c0000/0x500000/0x600000/0x710000`).
  `0x4c0000` = `0xbc0000 − 0x700000`, the same −`0x700000` that separates GX80/G7 memmode and the funnel's
  RAM block.
- Two explanations: (1) something copies postboot2-like data over the program's upper part after boot, so
  the tail is in an active buffer (**unsafe**); (2) the service-mode read aliases this range to
  `+0x700000`, so the dump doesn't describe the tail at all.
- **Alias test (read-only, 3 blocks):** read `0x710000` and `0xe10000` and compare; read a program address
  above `0x4c0000` (e.g. `0x6d0000`) and compare with the image. Identical `0x710000`/`0xe10000` together
  with a program mismatch points to (2).
- **Read hazard:** reads at `0x4b0000` and at `0x0f0000` (program code) each stopped the service dispatcher
  (USB timeout, needs a battery pull; read-only, no harm done). Every successful read this session was
  `>= 0x4c0000` (`0x700000..0x820000`, `0x01b6d000`, `0x0355b000`). Keep live reads `>= 0x4c0000`, and run
  the alias test in this order: `0x710000`, `0x7a2000`, then `0xe10000`, `0xea2000`. The pattern itself (low
  program area unreadable, everything from `0x4c0000` up readable) is a clue that the service window maps
  this range differently from the CPU.

### Result of the careful retry (2026-12-27): tail REJECTED as a load address
After a clean power cycle (USB device 015, then 017) and with the camera on its live-view screen, the anchor
windows read fine and confirmed all three anchors again. A single 1 KiB read at `0x710000` then hung the
dispatcher, as in the two attempts before it. The same block had dumped cleanly in the first session. So
the service-mode readability of `0x700000..0x820000` changes over time, and its contents (postboot2 bytes,
then zeros) don't match the program image. Whatever owns the region, it is not an unused, stable tail.
**The program tail is rejected as `load_addr`** (`build_loader.py` now refuses `0x7a3000`). There is no
validated G7 load region. Next steps are static: a small reserved gap the firmware never touches, or a split
load (code and working memory in separately validated places).

## Static search for a load region (2026-12-27): the 0x3c518..0x3f000 gap
**Startup table.** The firmware's ARM startup table (G7 `0x3bf60`, GX80 `0x3c508`; handler `0x200c4` = copy,
`0x200e0` = zero-fill) lists every RAM region set up at boot:

| src | dst | len | kind |
|---|---|---|---|
| `0x3c104` | `0x1b00000` | `0x414` | copy |
| `0x73771c` | `0x1b20000` | `0x6b7d8` | copy |
| `0xb43410` | `0x3500000` | `0x6dc48` | copy |
| `0xef9e28` | `0x3720000` | `0x24fd00` | copy |
| `0x13b4e54` | `0x3f64000` | `0x2b5a0` | copy |
| (`0x3c518`) | `0x1b00414` | `0x1b280` | zero |
| (`0x3c518`) | `0x3400000` | `0x9d0` | zero |

The GX80 table has the same shape. On the GX80, `0x7707ec..0x7dd3ec` is copied out at boot and its FAR/NOVA
region sits right after it, which is why the GX80's image tail is free.

**Gaps examined:**
- `0x55000..0xa0000` (300 KiB of `0xFF`, same address in both firmwares): **REJECTED.** G7 `0x2ea8c0` (=
  GX80 `0x318198`) sets up a chain of runtime buffers there: `0x55000`, `0x59000` (+0x4000), `0x80800`
  (+0x27800), `0x84800`, `0x84c00`.
- `0x7a2ef4..0x820000` (the tail): **REJECTED** (live evidence above).
- **`0x3c518..0x3f000` (10.7 KiB): CANDIDATE.** It starts exactly where the last startup source ends
  (`0x3c104+0x414`), and no startup step writes it. Of the 685 firmware words with values in
  `0x3c518..0x40000`, none is a real pointer into it: they are startup-table entries, masks, size constants,
  or a `tbb` jump table misread as code. It has the same layout as the GX80 area that holds the proven-safe
  loader blob (`0x3f000`), loader status (`0x3f100`) and NOVA USB mailbox (`0x3f140`).
  Limit: service-mode reads below `0x4c0000` hang, so this gap **can't be checked live**. Validation is
  static only.

**Fit:** the headless M0 prototype (`../m0/`, fixed LUT, no UI) is a 1,074 B file + 5.1 KiB BSS, ending at
`0x3e844` when loaded at `0x3d000` (the task stack is kernel-allocated, `stk = NULL`). `build_loader.py
--load-addr 0x3d000 --max-len 0x2000` makes a loader that reads at most 8 KiB, so the read can never reach
the blob. `--max-len` re-encodes the blob's `mov.w r2,#0x100000`, and the builder refuses any window that
overlaps `0x3f000`. Full NOVA cannot fit here; this is an M0-only home.

## A bigger home for M1/M2 (2026-12-27): the firmware's allocators
**M0 moved to `0x3c800`** (own 2 KiB stack, see below): 1,110 B file + BSS, ends `0x3e868`; loader `--load-addr
0x3c800 --max-len 0x2800` (the read window ends exactly at the blob, `0x3f000`).

**Pool API on the G7** (GX80 v1.2 = v1.3 addresses, matched): `ref_mpl` `0x339c8` (41/41), `rel_mpl` `0x2ef4c`
(41/41), `pget_mpl` `0x2e724` (31/40, same −`0x2f8` shift). Kernel tables: pool count `*(0x1b001d0)`, pool
control blocks `0x1b16f78[id-1]`. `cre_mpl` = `0x2d39c(id, {attr, size, base})`; internal `0x2d334`.

**Pools are fixed and fully assigned.** Kernel config `0x27360…` creates them one by one at fixed bases:
1 `0x27cbabc`/`0x4000`, 2 `0x27cfabc`/`0x10000`, 3 `0x27dfabc`/`0x48400` (movie/playback pool, same size as the GX80's),
4 `0x2827ebc`/`0x20000`, 5 `0x2847ebc`/`0x10000`, 6 `0x2857ebc`/?, 7 `0x2859ebc`/`0xa000`, 8 `0x2863ebc`/?, 9
`0x2865ebc`/`0x5000`, 10 `0x286aebc`/`0x4000`, then fixed-size pools from `0x286eebc`. There are no gaps between them.

**The kernel heap is 4 KiB.** `0x30a46` → `0x31128(cb 0x1b1ae84, name, base, 0x1000)`; `0x30a1a(size)` serves
`stk = NULL` stacks and base-less pools. Too small for NOVA, and possibly full after boot, so **M0 now passes its
own stack**.

**`0x55000..0xa0000` stays rejected:** its main buffer pointer (`0x1b77190` → `0x59000`) is read by ~19 functions,
including `0xe2918`/`0xe7e8e…0xe8de4` next to the image-engine LUT writers, so it is used during shooting.

**Conclusion: no big fixed free region exists.** The remaining route for M1/M2 is to **measure pool usage live**
(read-only, at addresses that read safely): the control blocks at `0x1b16f78` and their free lists in all modes
(live view, menu, playback, 4K/FHD recording). A pool whose peak use always leaves, say, ≥64 KiB free could lend
NOVA a permanent block via `pget_mpl` at boot. The GX80 notes put pool 3 at ~287 KiB free in live view, but its
recording/playback peak was never measured. The small bootstrap in the `0x3c518` gap would allocate the block
and load a relocatable NOVA into it.

### Live pool measurement (2026-12-27, `poolscan.py`, control blocks only; data in `pools/`)
Total free bytes per pool, read from each control block's `+0x08` (what `ref_mpl` reports). The UI anchors
confirmed each state: menu = app 2 / screen 1 / memmode 0x1a; playback = app 5 / screen 0x3001 / memmode 2;
4K recording = app 1 / screen 0x1001 / memmode 0x1a (pools 7–9 moved only there).

| pool | base | size | live | menu | playback | video play | 4K rec | min free |
|---|---|---|---|---|---|---|---|---|
| 1 | `0x027cbabc` | 16 KiB | 0x3fb4 | = | = | = | = | 0x3fb4 |
| 2 | `0x027cfabc` | 64 KiB | 0xffdc | = | = | = | = | 0xffdc |
| **3** | `0x027dfabc` | **289 KiB** | 0x47928 | = | = | 0x45718 | 0x45d88 | **0x45718 (277 KiB)** |
| **4** | `0x02827ebc` | **128 KiB** | 0x1f33c | = | = | 0x1edb8 | 0x1ecc0 | **0x1ecc0 (123 KiB)** |
| 5 | `0x02847ebc` | 64 KiB | 0xfd18 | = | = | 0xfa4c | 0xf970 | 0xf970 |
| 6 | `0x02857ebc` | 8 KiB | 0x1ff8 | = | = | = | = | 0x1ff8 |
| 7 | `0x02859ebc` | 40 KiB | 0x9ff8 | = | = | 0x9d24 | 0x8fdc | 0x8fdc |
| 8 | `0x02863ebc` | 8 KiB | 0x1ff8 | = | = | 0x1f34 | 0x1920 | 0x1920 |
| 9 | `0x02865ebc` | 20 KiB | 0x4f2c | = | = | 0x4e00 | 0x4c54 | 0x4c54 |
| 10 | `0x0286aebc` | 16 KiB | 0x3ff8 | = | = | = | = | 0x3ff8 |
| **11** | `0x0289b578` | **96 KiB** | 0x17ff8 | = | 0x15c1c | 0x14c8c | 0x15c10 | **0x14c8c (83 KiB)** |

**Reading:** the pools are nearly idle in every state measured. Pool 3 (the GX80's movie/playback pool) peaks at
~12 KiB used and pool 4 at ~5 KiB. A permanent block for M1/M2 (~60 KiB code+BSS without fonts) looks
affordable from pool 3 (e.g. 128 KiB, leaving ~150 KiB above the observed peak) or pool 4 (64 KiB, leaving ~59 KiB).

**Not yet covered:** (1) these are *total* free bytes; the largest single free block (fragmentation) needs
`--walk`, which reads pool memory (`0x27…`, never read before; try one pool). (2) Point samples: short peaks
(record start/stop, writing the clip at stop) can be missed; repeat during start/stop. (3) Untested modes: FHD
high-speed, 4K Photo / Post Focus, in-camera RAW processing, Wi-Fi, firmware update. (4) The GX80 lease rule
(keep ≥128 KiB free in pool 3) is the conservative precedent.

**Pool 3 walk (`--walk --pools 3`, after the 4K recording stopped):** reading pool memory (`0x27…`) works; no
hang. 25 blocks (24 walked from the cursor `0x27e058c`), 23 free, **largest free block `0x442f4` = 272.7 KiB**
of `0x47928` total free. So pool 3's free space is one block plus small leftovers.

**Design consequence:** a bootstrap that calls `pget_mpl(3, size)` once at boot, when the pool is at its
emptiest, gets a contiguous block (e.g. 128 KiB) and still leaves ~145 KiB in one piece for the movie/playback
engine, against an observed peak of ~12 KiB. The block's address depends on what was allocated first (about
2.8 KiB is permanently in use), so NOVA in that block must be **position-independent or relocated by the
bootstrap** (the gap-resident M0 code knows the address `pget_mpl` returns and can apply a small relocation
table). Still unmeasured: short peaks around record start/stop, and the untested modes listed above.

**Burst shooting (`--watch 180`, 3,495 samples at ~20/s, owner shooting long H bursts):** the lowest free per
pool over the whole 3 minutes: pool 3 `0x452b8` (276.7 KiB, at 142.5 s; ~12.3 KiB used at peak), pool 4
`0x1e70c` (121.8 KiB), pool 11 `0x14398` (80.9 KiB), pool 5 `0xf868`, pool 7 `0x9acc`, others ≥95%. Burst
buffers don't come from these pools. Pool 3's worst case across every state measured is still ~12 KiB used.
