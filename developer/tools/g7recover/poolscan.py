#!/usr/bin/env python3
"""Measure the G7's µITRON variable memory pools live (READ-ONLY, opcode 0x5c only).

Goal: find a pool whose peak use, across every camera mode, still leaves a large free block, so a small NOVA
bootstrap could take a permanent block from it at boot (see loader/MEMMAP.md "A bigger home").

Layout (from G7 firmware 2.2, static analysis):
  pool count            *(u32*)0x1b001d0                      (ref_mpl 0x339c8 bounds check)
  control-block table   0x1b16f78[id-1] -> CB                 (cre_mpl internal 0x2d334 stores it)
  CB address            0x1b16840 + id*0x54                   (0x2d334: 0x1b16894 + (id-1)*0x54)
  CB +0x00 'BYTE' 0x42595445, +0x08 free bytes (ref_mpl fmplsz), +0x0c block count, +0x14 first block,
     +0x18 base, +0x1c size&~3, +0x40 attr, +0x44 size, +0x48 base arg, +0x4c actual base
  block: {u32 next, u32 tag}; tag 0xffffeeee = free; size = next - block - 8   (ref_mpl walk 0x33a24)

By default only the control blocks are read (addresses in 0x1b0xxxx/0x1b1xxxx, which read safely). --walk also
reads each block header inside pool memory (0x27c..0x28x..), which has NOT been read before: a read there can
hang the service dispatcher (battery pull to recover, nothing is written).

  python3 poolscan.py --snapshot liveview --out pools_liveview.json
  python3 poolscan.py --snapshot liveview --walk --pools 3 --out pools_liveview_w.json
  python3 poolscan.py --summary pools_*.json
"""
import argparse
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ramdump  # noqa: E402

POOL_COUNT = 0x1B001D0
CB_TABLE = 0x1B16F78
CB_BASE = 0x1B16840
CB_STRIDE = 0x54
FREE_TAG = 0xFFFFEEEE
MAGIC = 0x42595445


class Reader:
    def __init__(self):
        ramdump._add_project_to_path()
        import gx80_usb_probe as mod
        self.mod = mod
        self.usb = mod.LibUSB()
        self.usb.open(0x04DA, 0x2370)
        self.cache = {}

    def block(self, a):
        b = a & ~0x3FF
        if b not in self.cache:
            self.cache[b] = ramdump._read_block(self.usb, self.mod, ramdump.SERVICE + b)
        return self.cache[b]

    def u32(self, a):
        if (a & 0x3FF) > 0x3FC:
            return int.from_bytes(bytes(self.block(a + i)[(a + i) & 0x3FF] for i in range(4)), "little")
        return struct.unpack_from("<I", self.block(a), a & 0x3FF)[0]

    def close(self):
        self.usb.close()


def snapshot(label, out, walk, pools, max_blocks):
    r = Reader()
    res = {"label": label, "pools": []}
    try:
        n = r.u32(POOL_COUNT)
        res["pool_count"] = n
        print(f"[{label}] pool count {n}", file=sys.stderr)
        for pid in range(1, min(n, 64) + 1):
            cb_tab = r.u32(CB_TABLE + (pid - 1) * 4)
            cb = CB_BASE + pid * CB_STRIDE
            if cb_tab not in (0, cb):
                print(f"  pool {pid}: table says CB {cb_tab:#x}, expected {cb:#x}; using the table", file=sys.stderr)
                cb = cb_tab
            if cb_tab == 0:
                res["pools"].append({"id": pid, "created": False}); continue
            f = [r.u32(cb + o) for o in range(0, CB_STRIDE, 4)]
            p = {"id": pid, "created": True, "cb": cb, "magic_ok": f[0] == MAGIC, "free": f[2], "nblocks": f[3],
                 "first": f[5], "base": f[0x4C // 4], "size": f[0x44 // 4], "attr": f[0x40 // 4]}
            if walk and (not pools or pid in pools) and p["magic_ok"]:
                blk, largest, nfree, seen = p["first"], 0, 0, 0
                lo, hi = p["base"], p["base"] + p["size"]
                while lo <= blk < hi and seen < max_blocks:
                    nxt, tag = r.u32(blk), r.u32(blk + 4)
                    if tag == FREE_TAG:
                        sz = (nxt - blk - 8) & 0xFFFFFFFF
                        nfree += 1; largest = max(largest, sz)
                    seen += 1
                    if nxt <= blk:
                        break
                    blk = nxt
                p.update({"walked": seen, "free_blocks": nfree, "largest_free": largest})
            res["pools"].append(p)
            print(f"  pool {pid:2d} base {p['base']:#010x} size {p['size']:#8x} free {p['free']:#8x}"
                  f" ({p['free'] * 100 // max(p['size'], 1):3d}%)" +
                  (f" largest {p['largest_free']:#x}" if "largest_free" in p else "") +
                  ("" if p["magic_ok"] else "  [CB magic mismatch]"), file=sys.stderr)
    finally:
        r.close()
    Path(out).write_text(json.dumps(res, indent=1))
    print(f"wrote {out}")
    return 0


def watch(label, out, seconds):
    """Re-read only the control blocks (cache cleared each pass) for `seconds`; keep min/max free per pool."""
    import time
    r = Reader()
    res = {"label": label, "watch_s": seconds, "samples": 0, "pools": []}
    try:
        n = min(r.u32(POOL_COUNT), 64)
        cbs = {}
        for pid in range(1, n + 1):
            cb = r.u32(CB_TABLE + (pid - 1) * 4)
            if cb:
                cbs[pid] = cb
        stats = {pid: {"min": None, "max": None, "t_min": None} for pid in cbs}
        size = {pid: r.u32(cb + 0x44) for pid, cb in cbs.items()}
        base = {pid: r.u32(cb + 0x4C) for pid, cb in cbs.items()}
        t0 = time.time()
        timeline = {}                                    # second -> {pool: min free in that second}
        while time.time() - t0 < seconds:
            r.cache.clear()
            t = time.time() - t0
            for pid, cb in cbs.items():
                f = r.u32(cb + 8)
                s = stats[pid]
                if s["min"] is None or f < s["min"]:
                    s["min"], s["t_min"] = f, round(t, 1)
                if s["max"] is None or f > s["max"]:
                    s["max"] = f
                sec = timeline.setdefault(int(t), {})
                sec[pid] = min(sec.get(pid, f), f)
            res["samples"] += 1
            if res["samples"] % 20 == 0:
                print(f"\r[{label}] {t:5.1f}s {res['samples']} samples", end="", file=sys.stderr, flush=True)
        print(file=sys.stderr)
        for pid in cbs:
            s = stats[pid]
            res["pools"].append({"id": pid, "created": True, "base": base[pid], "size": size[pid], "free": s["min"],
                                 "max_free": s["max"], "t_min": s["t_min"]})
            print(f"  pool {pid:2d} size {size[pid]:#8x} min free {s['min']:#8x} ({s['min'] * 100 // max(size[pid], 1):3d}%)"
                  f" at {s['t_min']}s, max {s['max']:#8x}", file=sys.stderr)
        res["timeline"] = {str(k): v for k, v in sorted(timeline.items())}
        print("  timeline, KiB free per 10 s window (min) for pools 3 / 4 / 11:", file=sys.stderr)
        for w in range(0, int(seconds), 10):
            secs = [timeline[k] for k in range(w, w + 10) if k in timeline]
            if secs:
                m = [min(x.get(p, 1 << 30) for x in secs) for p in (3, 4, 11)]
                print(f"    {w:4d}-{w + 10:<4d}s  {m[0] / 1024:6.1f} {m[1] / 1024:6.1f} {m[2] / 1024:6.1f}", file=sys.stderr)
    finally:
        r.close()
    Path(out).write_text(json.dumps(res, indent=1))
    print(f"wrote {out} ({res['samples']} samples)")
    return 0


def summary(files):
    snaps = [json.loads(Path(f).read_text()) for f in files]
    ids = sorted({p["id"] for s in snaps for p in s["pools"] if p.get("created")})
    print("pool  base        size      " + "  ".join(f"{s['label'][:10]:>10s}" for s in snaps) + "   min free")
    for pid in ids:
        row, frees, base, size = [], [], None, None
        for s in snaps:
            p = next((q for q in s["pools"] if q["id"] == pid), None)
            if not p or not p.get("created"):
                row.append(f"{'-':>10s}"); continue
            base, size = p["base"], p["size"]
            v = p.get("largest_free", p["free"])
            frees.append(v); row.append(f"{v:#10x}")
        print(f"{pid:4d}  {base or 0:#010x}  {size or 0:#8x}  " + "  ".join(row) + f"   {min(frees) if frees else 0:#x}")
    print("(values = largest free block when walked, else total free)")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--snapshot", metavar="LABEL")
    ap.add_argument("--out")
    ap.add_argument("--walk", action="store_true", help="also walk block headers inside pool memory (see warning)")
    ap.add_argument("--pools", type=lambda s: {int(x) for x in s.split(",")}, default=set())
    ap.add_argument("--max-blocks", type=int, default=400)
    ap.add_argument("--summary", nargs="+")
    ap.add_argument("--watch", type=float, metavar="SECONDS",
                    help="with --snapshot LABEL: sample the control blocks repeatedly and keep the minimum free")
    a = ap.parse_args()
    if a.snapshot:
        if not a.out:
            ap.error("--snapshot needs --out")
        if a.watch:
            return watch(a.snapshot, a.out, a.watch)
        return snapshot(a.snapshot, a.out, a.walk, a.pools, a.max_blocks)
    if a.summary:
        return summary(a.summary)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
