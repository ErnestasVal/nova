#!/usr/bin/env python3
"""Locate the G7's runtime UI-state RAM variables by value-transition diffing (READ-ONLY).

Why this tool exists
--------------------
The Live-LUT apply path (hook site + register getter + register layout) is fully ported at the
address level (see port/LUT-ENGINE.md). The *only* firmware state the apply path still needs is the
"is it safe to install the image-engine hook yet" gate, which NOVA reads straight from two RAM
variables (fw.c, via gx80_state.h):

    st_ui_app()  ==  *(u32*)0x01d6dbd4   ->  1 on the shooting (rec) screen           [GX80 v1.2]
    memmode      ==  *(u32*)0x03c5b1f4   ->  0x18 in live-view recording mode         [GX80 v1.2]

These are RAM *variables*, not code: they do not relocate by byte-signature, so match_gx80.py cannot
find them. On the GX80 they were originally found by RAM-dump inspection across camera states
(gx80_state.h header: "Static analysis + RAM dumps"). The G7 twins must be found the same way.

This tool does exactly that, and nothing else: it takes READ-ONLY 1 KiB block dumps (ramdump.py's
opcode 0x5c, never the 0x9c write op) of the RAM windows where the GX80 keeps this state, in two
camera states you set between runs, and reports the addresses whose 32-bit value made the expected
transition. It is region-agnostic within the scanned windows, so it still works if the G7 places the
variables at shifted addresses.

A third anchor, st_recording() (GX80 ST_S2+0x3d1 / +0x8f7), is NOT required for first bringup: it can
be stubbed to 0 (not recording) safely -- the GX80 applies LUTs while recording too. Resolve it later
with a recording-vs-idle diff (--want-byte 1 over a movie-record state) once the LUT path runs.

Usage (camera in service mode, USB 04da:2370)
---------------------------------------------
  # 1. Put the camera on the plain live-view shooting screen, then:
  python3 statefind.py --snapshot liveview --out g7_state_live.bin
  # 2. Enter the main menu (or playback), then:
  python3 statefind.py --snapshot menu     --out g7_state_menu.bin
  # 3. Diff for the two anchors (no camera needed):
  python3 statefind.py --resolve g7_state_live.bin g7_state_menu.bin

The default windows now cover the G7 anchors that static analysis predicted (src/g7_state.h). --resolve
prints CONFIRMED/MISMATCH for each before the generic diff. GX80_WINDOWS holds the original GX80 clusters,
for reference. Everything here is read-only:
RAM is lost at power-off, so this cannot modify or brick the camera.
"""
import argparse
import struct
import sys
from pathlib import Path

# Import the read-only transport + block reader from ramdump.py (same directory).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ramdump  # noqa: E402  (reuses SERVICE, BLOCK, _read_block, _add_project_to_path)

# RAM windows to scan (start, length), covering the GX80 v1.2 state clusters with margin:
#   0x01d60000..0x01d90000  UI/status (st_ui_app 0x01d6dbd4, st_cam_mode 0x01d78cd0, card 0x01d786xx)
#   0x01f50000..0x01fd0000  settings working copy (ST_S 0x01f600c8, ST_S2 0x01f5d0c8, key-scan)
#   0x03c50000..0x03c70000  memmode (0x03c5b1f4) + palette/language (0x03c64e70)
GX80_WINDOWS = [
    (0x01D60000, 0x00030000),
    (0x01F50000, 0x00080000),
    (0x03C50000, 0x00020000),
]
# The first G7 run over GX80_WINDOWS found nothing usable: the 0x01f5/0x03c5 windows read back all zero, and
# the two 0x01d6 "hits" were records in a log. Static analysis (src/g7_state.h header) then placed the G7
# anchors elsewhere. These windows cover them with 4 KiB of context each:
DEFAULT_WINDOWS = [
    (0x01B6D000, 0x00001000),   # UI-app record 0x01b6d8e8 (st_ui_app +4 = 0x01b6d8ec), st_ui_screen 0x01b6d8bc
    (0x0355B000, 0x00001000),   # memmode 0x0355b18c
]
# G7 anchors predicted by static analysis: (name, address, width, expected live-view value)
# (the last field says whether the value must also change in the menu: the menu may be drawn over live view
#  without leaving the live-view memory mode, so memmode only has to show 0x1a on the live-view screen)
G7_EXPECTED = [
    ("st_ui_app", 0x01B6D8EC, 4, 0x1, True),
    ("st_ui_screen", 0x01B6D8BC, 2, 0x1001, True),
    ("memmode", 0x0355B18C, 4, 0x1A, False),
]


def _parse_windows(spec: str):
    out = []
    for part in spec.split(","):
        a, b = part.split(":")
        out.append((int(a, 0), int(b, 0)))
    return out


def snapshot(windows, out: Path, label: str) -> int:
    """Read every window and write one flat file: a small header index + concatenated bytes."""
    ramdump._add_project_to_path()
    import gx80_usb_probe as mod  # the installer's read-only transport

    usb = mod.LibUSB()
    try:
        usb.open(0x04DA, 0x2370)
    except Exception as e:
        print(f"could not open 04da:2370: {e}\nIs the camera in service mode?", file=sys.stderr)
        return 1
    blobs = []
    try:
        for (start, length) in windows:
            assert start % ramdump.BLOCK == 0 and length % ramdump.BLOCK == 0, "windows must be 1 KiB aligned"
            buf = bytearray()
            n = length // ramdump.BLOCK
            for i in range(n):
                sa = ramdump.SERVICE + start + i * ramdump.BLOCK
                buf += ramdump._read_block(usb, mod, sa)
                if (i + 1) % 32 == 0 or i + 1 == n:
                    print(f"\r[{label}] {start:#010x} {i + 1}/{n} blocks", end="", file=sys.stderr, flush=True)
            print(file=sys.stderr)
            blobs.append((start, bytes(buf)))
    finally:
        usb.close()
    # file format: b"GSTF", nwin, then per window (start u32, len u32), then the bytes in order
    with open(out, "wb") as f:
        f.write(b"GSTF")
        f.write(struct.pack("<I", len(blobs)))
        for (start, data) in blobs:
            f.write(struct.pack("<II", start, len(data)))
        for (_, data) in blobs:
            f.write(data)
    print(f"wrote {out} ({sum(len(d) for _, d in blobs)} bytes over {len(blobs)} windows)")
    return 0


def _load(path: Path):
    raw = Path(path).read_bytes()
    assert raw[:4] == b"GSTF", f"{path}: not a statefind snapshot"
    nwin = struct.unpack_from("<I", raw, 4)[0]
    hdr = 8
    meta = []
    for _ in range(nwin):
        start, ln = struct.unpack_from("<II", raw, hdr)
        hdr += 8
        meta.append((start, ln))
    wins = {}
    off = hdr
    for (start, ln) in meta:
        wins[start] = raw[off:off + ln]
        off += ln
    return wins


def resolve(live: Path, menu: Path, want_app=1, want_mode=0x18) -> int:
    """Report u32 addresses that are `want` in `live` and different in `menu` (and vice-versa sanity)."""
    L, M = _load(live), _load(menu)
    if L.keys() != M.keys():
        print("snapshots cover different windows; re-take both with the same --windows", file=sys.stderr)
        return 2

    def scan(want):
        hits = []
        for start, ld in L.items():
            md = M[start]
            n = min(len(ld), len(md))
            for o in range(0, n - 3, 4):
                lv = struct.unpack_from("<I", ld, o)[0]
                if lv != want:
                    continue
                mv = struct.unpack_from("<I", md, o)[0]
                if mv != want:                       # changed away from `want` off the shooting screen
                    hits.append((start + o, lv, mv))
        return hits

    def val(W, addr, width):
        for start, d in W.items():
            if start <= addr and addr + width <= start + len(d):
                return int.from_bytes(d[addr - start:addr - start + width], "little")
        return None

    print("static-analysis anchors (src/g7_state.h):")
    for name, addr, width, want, must_change in G7_EXPECTED:
        lv, mv = val(L, addr, width), val(M, addr, width)
        if lv is None:
            print(f"  {name:12s} {addr:#010x}  not in these snapshots (re-take with the default --windows)")
            continue
        ok = "CONFIRMED" if lv == want and (mv != want or not must_change) else "MISMATCH"
        rule = f"want live={want:#x}" + (", menu different" if must_change else "")
        print(f"  {name:12s} {addr:#010x}  live={lv:#x} menu={mv:#x}  {rule}  -> {ok}")
    print()

    app_hits = scan(want_app)
    mode_hits = scan(want_mode)
    print(f"st_ui_app  candidates (==0x{want_app:x} in live-view, != in menu): {len(app_hits)}")
    for a, lv, mv in app_hits[:40]:
        print(f"  {a:#010x}  live={lv:#x} menu={mv:#x}")
    print(f"memmode    candidates (==0x{want_mode:x} in live-view, != in menu): {len(mode_hits)}")
    for a, lv, mv in mode_hits[:40]:
        print(f"  {a:#010x}  live={lv:#x} menu={mv:#x}")
    if len(app_hits) == 1:
        print(f"\n=> G7 st_ui_app address = {app_hits[0][0]:#010x}")
    if len(mode_hits) == 1:
        print(f"=> G7 memmode   address = {mode_hits[0][0]:#010x}  (live-view value 0x{want_mode:x})")
    if not app_hits and not mode_hits:
        print("\nNo candidates. The G7 likely shifts this region: widen --windows and re-snapshot,")
        print("or cross-check with a third state (playback) to narrow a noisy list.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--windows", type=_parse_windows, default=DEFAULT_WINDOWS,
                    help="comma-separated start:len windows (hex ok), each 1 KiB aligned")
    ap.add_argument("--snapshot", metavar="LABEL", help="take a read-only dump in the current camera state")
    ap.add_argument("--out", help="output file for --snapshot")
    ap.add_argument("--resolve", nargs=2, metavar=("LIVE", "MENU"),
                    help="diff a live-view snapshot against a menu snapshot for the two anchors")
    ap.add_argument("--want-app", type=lambda s: int(s, 0), default=1)
    ap.add_argument("--want-mode", type=lambda s: int(s, 0), default=0x1A,
                    help="memmode live-view value (G7 0x1a per memmode_get 0x2ab9c2; GX80 was 0x18)")
    a = ap.parse_args()

    if a.snapshot:
        if not a.out:
            ap.error("--snapshot requires --out")
        return snapshot(a.windows, Path(a.out), a.snapshot)
    if a.resolve:
        return resolve(Path(a.resolve[0]), Path(a.resolve[1]), a.want_app, a.want_mode)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
