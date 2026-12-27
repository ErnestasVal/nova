# Gate 3 — scoping a NOVA port to the Lumix DMC-G7

Gates 1 (AES key) and 2 (ECDSA bypass) are solved and verified (see `README.md` / project memory).
Gate 3 is the actual engineering: making NOVA's code run on G7 firmware. This document scopes it —
what transfers for free, what must be re-derived, in what order, and where the risk is.

**One-line summary:** NOVA = a big *firmware-independent* app layer (transfers nearly free) sitting on a
small-but-deep *firmware-interface* layer (~900 G7 addresses to re-derive, almost all by hand). The port
is not about new code; it's about re-locating every firmware address NOVA touches in a *different* camera's
firmware, where the v1.2→v1.3 auto-relocator does **not** apply.

---

## 1. What transfers (almost) for free

NOVA's own application code is plain freestanding ARM C with no firmware addresses — it only needs the
platform layer (section 2) underneath. These files should compile for the G7 essentially unchanged:

- **Renderer & design system:** `gfx.c`, `ui.c`, `assets.c` (generated fonts/icons)
- **Menu engine & content:** `menu.c`, `pages.c`, `can.c` (film canisters), `filmdb.c`
- **Colour/LUT math:** `looks.c`, `lut3d.c` (register *encoders* are GX80-specific — see §4), `lutc.c`, `cube.c`, `vlogluts.h`, `lmonod.inc`
- **Grain math:** `monograin.c`, the G9 grain kernel (`g9grain.c` logic; its *hook* is firmware-specific)
- **S9 menu UI logic:** `s9menu.c` rendering (its *native bridge* `natmenu.c` is GX80-specific — see §4)
- **i18n:** `i18n.c` + `NOVALANG.BIN`
- **Card data:** `NOVALUTS.BIN`, `NOVALANG.BIN`, theme images — all camera-independent

Also free: the whole PC simulator, generators, LUT/film/lang pipelines, and `gx80_sign.py` (G7 signing is
byte-identical). **These are the majority of NOVA's source lines** and need little or no change.

---

## 2. The firmware-interface layer (what gate 3 is)

Everything below is GX80 firmware v1.2 addresses in `sdk/gx80.h` and `src/`. Each must be re-found in the
decrypted **G7** program (`decrypted_g7/program.plaintext.bin`). Tiers are by difficulty × dependency.

### Tier 1 — platform layer: small, well-defined, tractable (~20 symbols)

`sdk/gx80.h` → a new `sdk/g7.h`. These are standard RTOS/libc-shaped functions, findable by signature,
call-pattern and nearby strings:

| Group | GX80 symbols |
|---|---|
| Filesystem | `fs_open 0x31777c`, `fs_read 0x317888`, `fs_write 0x3178c6`, `fs_close 0x31787a`, `fs_seek 0x317902` |
| Timing/task (uITRON/ThreadX-like) | `os_sleep_ms 0x2e53c`, `acre_tsk 0x2cc70`, `dly_tsk`, `sys_ticks 0x325e8`, `get_pri 0x2e680`, `chg_pri 0x2ce18` |
| Caches / IRQ (ARM-mode) | `dcache_clean 0x43413c`, `icache_invalidate_all 0x434250`, `irq_lock 0x31ccc`, `irq_restore 0x31d60` |
| Indicator / loader status | `indicator_set 0x243c2e`, `loader_status @0x3f100` |

This is the **critical path**: with Tier 1 + Tier 1b, NOVA's task can start and run on the G7 (prove-execution MVP).

### Tier 1b — boot & firmware id (small)

- `fwid.h` → 4 G7 firmware-detection words (pick 4 BL sites whose encoding is version-unique; one firmware only here, so it's a presence check).
- SD-boot loader: the `GX80LDR.BIN` loader blob (loads payload to RAM, jumps). Its source isn't in this repo; the G7 needs its own loader that the camera's modified firmware will call. **Open dependency** (the loader sources are not public; see `DEVELOPERS.md §13`).
- `nova_entry` / `nova_task` start conditions: the GX80 waits for "UI app 1, live-view memory mode 0x18, postboot1 present" — the G7's equivalent ready-state must be found.

### Tier 2 — memory map (must re-derive, moderate)

NOVA needs free G7 RAM. On GX80: payload base `0x800000`, image ceiling `0x910000`, FAR NOLOAD region
`0x7dd300..0x800000` (free tail of the program image), a menu-time lease from a firmware pool at
`0x02e2baa0`, the R1 webcam arena `0x0c400000`. All of these are GX80 layout and must be re-mapped on the
G7 (where is free RAM, where is the program's tail, which pools exist). Methodical but camera-specific.

### Tier 3 — display ownership (the hardest piece)

`disp.c` + `hud.c` own the screen while NOVA draws. This is the deepest firmware coupling and timing-critical:

- present/buffer-swap funnel `0x964408`, visibility applier `0x2b583c`, swap chain `0x973d88→0x966cf0→0x9720e4`, OSD buffers, HUD compositor hook in the firmware's present path.

Getting this right on the G7 is the make-or-break for the menu and overlays, and the least amenable to
automation. **Budget most of the risk here.**

### Tier 3 — features (the bulk of the addresses; mostly independent & optional)

Each feature patches specific G7 code/data. They're largely independent, so a port can add them one at a
time, and a minimal NOVA can **omit** most. Address density (unique firmware literals per file):

| File | ~addrs | Feature | MVP? |
|---|---|---|---|
| `pstyle.c` | 270 | photo-style apply pipeline (AE/param task internals: `0x206fc5c` recompute, `0xe0bc4` apply, holders) | later |
| `expo.c` | 45 | 4K 24p, Synchro Scan, EC-in-M, Auto-ISO limits | later |
| `natmenu.c` + s9 bridge | 38+ | S9-menu native settings bridge (145 settings → firmware screens) | **no** (build `S9=0`) |
| `feat.c` | 20 | looks, Live LUT, video options, autosave, 4K bitrate | partial |
| `opengate.c` | 17 | open-gate 4:3 sensor patches | later |
| `g9_night/rating/camset/folder/afscope/fnx` | ~40 | ported G9 handling tools | later |
| `theme2.c` | 15 | camera-menu theme | **no** |
| `g9grain.c` | 7 | fine film grain (worker hook `0xe36c6`) | later |
| `hud.c` | 10 | status chip, frame guides, rec frame | after Tier 3 display |

The **3D-LUT register encoders** in `lut3d.c` (the image-engine hook + register image offsets `+0x10/+0x2e/
+0x44/+0x4c`, mode-7 push) are the heart of films/LUTs and are GX80 image-engine specific — these must be
re-derived for the G7's colour stage before any film/LUT feature works.

---

## 3. Why the v1.2→v1.3 auto-relocator will NOT carry the G7

`tools/port13/` relocates 918 addresses v1.2→v1.3 automatically because v1.3 is *the same source recompiled*
with ~a dozen edits (piecewise-constant shifts, function-hash match on unchanged code). The G7 is a
**different firmware build** (different camera, likely different compiler/version, different layout): function
hashes won't match and there's no global shift. So:

- **Reusable from port13:** the workspace model, the verified-original-byte discipline, the `addrmap`/TSV
  format, `extract_addrs.py`'s literal inventory of what NOVA references.
- **NOT reusable:** `fwreloc.py`'s automatic matching. Address discovery on the G7 is **manual RE** per site,
  anchored by strings, constants, call graphs and structural similarity.
- **Wild card (favourable):** the G7 and GX80 are close-generation (2015/2016, 16 MP Venus) and the G7 has
  mirrored the GX80 at every turn so far (program @ `0x20000`, identical signing). They likely share a lot of
  Panasonic source, so *fuzzy* function matching (sequence/constant-anchored, not exact-hash) may recover a
  meaningful fraction automatically. Worth building once the GX80 decrypted program is available to diff
  against (it is **not** in this repo — bring your own, per `DEVELOPERS.md §6.1`).

---

## 4. Recommended order (de-risk first, smallest provable steps)

0. **Set up a disassembler** (capstone isn't installed here) + a G7 firmware workspace: put
   `decrypted_g7/` where the port tools expect it, add a G7 slot. Optionally obtain the GX80 decrypted
   program to enable GX80↔G7 diffing.
1. **Tier 1 platform layer → `sdk/g7.h`.** Re-find the ~20 fs/task/cache/irq symbols. Anchor by strings
   ("open", file paths), kernel call patterns, and the GX80 functions' structure. *Milestone: compiles.*
2. **Tier 1b boot:** G7 `fwid`, ready-state, and a loader path. *Milestone: NOVA task starts; the start-up
   indicator blinks — **prove-execution MVP**, no drawing yet.*
3. **Tier 2 memory map:** locate free RAM / FAR tail / pools on the G7. *Milestone: NOVA image fits and runs
   stably.*
4. **Tier 3 display ownership (the risk):** port `disp.c`/`hud.c`. *Milestone: a HUD chip draws, then the full
   NOVA menu renders. This is the real "NOVA runs on a G7" moment.*
5. **Features, one at a time**, cheapest-first: the 3D-LUT encoder (`lut3d.c`) → films/Live-LUT (`feat.c`),
   then exposure tools, then the rest. Ship `S9=0`, no theme, no open-gate initially.
6. **Test** in the emulator against the G7 workspace (mirror `developer/test/` harnesses for the G7).

---

## 5. Honest effort read

- **Tiers 1–2** are tractable and well-bounded (~25 symbols + a memory map) — the realistic first target.
- **Tier 3 display ownership** is the single hardest, highest-risk piece; everything visual depends on it.
- **Features** are a long tail: individually scoped, mostly optional, parallelizable. `pstyle.c` (270 addrs)
  and the S9 native bridge are the biggest and are both omittable from a first release.
- Net: a **minimal, LUT/film-focused NOVA** on the G7 is a realistic goal; **full feature parity** is a large,
  long project dominated by the display layer and the two big feature clusters.

The good news stands: nothing here is blocked by an unknown anymore. Gate 3 is *work*, not *risk*.

---

## Progress log (static analysis from the firmware image)

**Platform layer — DONE and cross-verified against GX80 v1.3** (`developer/sdk/g7.h`):
caches/IRQ, the file API (`fs_open 0x2bf1cc` … byte-identical to GX80's), and the kernel set
(`acre_tsk 0x2c978`, `sys_ticks 0x32348`, `dly_tsk 0x2e244`, `get_pri 0x2e388`, `chg_pri 0x2cb20`,
`indicator_set 0x23ca96`). Every address was confirmed by `match_gx80.py` against the decrypted GX80
firmware. **`fwid` DONE** (`developer/sdk/g7_fwid.h`).

**Tier-2 memory map — partial:** the G7 program content ends at RAM `0x7a2ef4`, leaving a **~512 KiB
contiguous free tail `0x7a2ef4..0x820000`** (all `0xFF`, unreferenced) — the FAR-region candidate for
NOVA's scratch/LUT tables. The *rest* of the memory map (where NOVA's ~1 MB image+BSS loads, the free
RAM arenas, the menu-time pool lease, the webcam ring) **cannot be derived from the firmware image** —
the GX80 map came from live RAM dumps. Completing Tier-2 needs **G7 RAM dumps over `04da:2370`**
(`ramdump.py` already does this).

**This is the boundary of static-from-image analysis.** What remains needs the camera (RAM dumps) or
is large from-scratch engineering: the SD-boot loader (sources not public even for the GX80), display
ownership (`disp.c`/`hud.c`), and the feature ports.
