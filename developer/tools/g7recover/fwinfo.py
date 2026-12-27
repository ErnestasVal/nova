#!/usr/bin/env python3
"""Offline: parse a Lumix UPD firmware package and list its partitions.

No camera, no key needed. Works on the stock downloaded firmware file.

    python3 fwinfo.py G7___V22.bin

For each partition it prints offset, size, flags (3 = 5-round AES-128-CBC, 2 = plaintext),
the per-partition IV and the stored plaintext SHA-256 (the oracle keyfind.py checks against).
"""
from __future__ import annotations

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))

import argparse
import struct
import sys

from _common import partitions


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("firmware")
    ap.add_argument("--model", help="override UPD model string (default: auto-detect)")
    a = ap.parse_args()
    data = __import__("pathlib").Path(a.firmware).read_bytes()

    model = data[12:28].split(b"\x00")[0]
    print(f"file            : {a.firmware}  ({len(data):,} bytes)")
    print(f"UPD model       : {model.decode('ascii','replace')!r}")
    print(f"header CRC32     : {struct.unpack_from('<I', data, 0x40)[0]:#010x}")
    parts = partitions(data, a.model.encode() if a.model else None)
    print(f"partitions      : {len(parts)}  "
          f"({sum(p['flags']==3 and p['bytes']>0 for p in parts)} encrypted, "
          f"{sum(p['flags']==2 and p['bytes']>0 for p in parts)} plaintext)")
    print()
    print(f"{'#':>2} {'name':12s} {'offset':>10s} {'size':>10s} {'flg':>3s}  {'iv':32s} sha256")
    for p in parts:
        print(f"{p['index']:>2} {p['name']:12s} {p['file_offset']:#010x} {p['bytes']:#010x} "
              f"{p['flags']:>3d}  {p['iv']:32s} {p['sha256']}")
    print()
    try:
        prog = next(p for p in parts if p["name"] == "program" and p["flags"] == 3)
        print(f"key-recovery target: partition 'program' at {prog['file_offset']:#x}, "
              f"{prog['bytes']:#x} bytes, sha256 {prog['sha256']}")
    except StopIteration:
        print("note: no encrypted 'program' partition found; pick another flags==3 partition as the oracle.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
