# G7 SD-boot loader

The GX80 SD loader is a ~124-byte blob injected into the firmware that, at each boot, opens
`a:\GX80LDR.BIN` from the card, reads it to RAM `0x800000`, checks the `GXLD` magic, flushes the
caches and jumps to `load+8` (NOVA). It is reached by one hook — a single `bl` in the boot path
patched to call the blob, which then tail-calls the original function so boot continues.

`loader_g7.json` is the **G7 port of that loader**, built by `build_loader.py` from the GX80 v1.3
loader by re-encoding its six call targets to the G7 addresses (all verified in `sdk/g7.h`):

| call | GX80 v1.3 | G7 |
|---|---|---|
| `fs_open`  | 0x317850 | 0x2bf1cc |
| `fs_read`  | 0x31795c | 0x2bf2d8 |
| `fs_close` | 0x31794e | 0x2bf2ca |
| `dcache_clean` (blx) | 0x43413c | 0x40d714 |
| `icache_invalidate_all` (blx) | 0x434250 | 0x40d828 |
| tail-call to original | 0x1a7862 | 0x2addf0 |

**Hook site: `0x2ae51e`** (old `fff767fc` = `bl 0x2addf0`, new `90f56ffd` = `bl 0x3f000`). CONFIRMED:
the G7 boot context around it is instruction-for-instruction identical (14/14) to the proven GX80 hook
at `0x1a7f5c`. **Blob injection `0x3f000` and loader_status `0x3f100` are free on the G7** (all 0xFF),
same as the GX80.

It plugs into the installer's existing `loader_json` recipe (`installer/gx80inst/package.py`) exactly
like the GX80 loader.

## The `load_addr` must be chosen for the G7 (brick-risk) — see MEMMAP.md
RAM dumps from the camera showed the GX80's `load_addr = 0x800000` is **INVALID on the G7**:
`0x800000..0x820000` is free (128 KiB) but `0x820000+` is live firmware, so a 1 MB payload there would
overwrite it. `build_loader.py` therefore **refuses `0x800000`** and requires an explicit `--load-addr`
in a validated free region. Candidates found (service-mode dump): `0x1db0000` (~5 MB) and `0xf20000`
(~3 MB); `loader_g7.json` currently uses `0x1db0000` but carries a `_WARNING` — it is **not flash-ready**
until that region is confirmed free across live-view/record/playback (not just service mode). Full RAM
map and method: [MEMMAP.md](MEMMAP.md). Everything else in the loader is confirmed against the firmware
image and the GX80 reference.
