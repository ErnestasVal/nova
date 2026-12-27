#!/usr/bin/env python3
"""Watch the G7 key-scan struct (READ-ONLY) and log every change with a timestamp, to map buttons/dials to bits.

The G7 key scan 0x2c8c8a is called from 0x2c9016 with r0 = 0x01dbe4fc (port/M1M2-FEASIBILITY.md). Press buttons
one at a time with a few seconds between them; each press shows up as a timestamped change.

  python3 keywatch.py --seconds 150 --out keys/keywatch.log
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from poolscan import Reader  # noqa: E402

KS = 0x01DBE4FC


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", type=lambda s: int(s, 0), default=KS)
    ap.add_argument("--len", type=lambda s: int(s, 0), default=0x80)
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    r = Reader()
    lines = []
    try:
        def snap():
            r.cache.clear()
            return [r.u32(a.base + o) for o in range(0, a.len, 4)]
        prev = snap()
        t0 = time.time()
        lines.append(f"base {a.base:#x} len {a.len:#x}; initial: " + " ".join(f"{w:08x}" for w in prev))
        n = 0
        while time.time() - t0 < a.seconds:
            cur = snap(); n += 1
            t = time.time() - t0
            for i, (p, c) in enumerate(zip(prev, cur)):
                if p != c:
                    lines.append(f"{t:7.2f}s +{i * 4:#04x}: {p:08x} -> {c:08x}  (xor {p ^ c:08x})")
            prev = cur
        lines.append(f"done: {n} samples in {a.seconds:.0f}s")
    finally:
        r.close()
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text("\n".join(lines) + "\n")
    print(f"wrote {a.out} ({len(lines)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
