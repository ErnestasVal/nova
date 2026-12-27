#!/usr/bin/env python3
"""Offline: decrypt every partition of a Lumix UPD package with a recovered key.

Verifies each encrypted (flags==3) partition against its stored SHA-256; a wrong key makes
every partition fail, which is how you know the key is wrong.

    python3 fwdecrypt.py --firmware G7___V22.bin --key <32-hex> --out decrypted_g7/
    python3 fwdecrypt.py --firmware G7___V22.bin --key <32-hex> --verify-only
"""
from __future__ import annotations

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))

import argparse
import sys
from pathlib import Path

from _common import partitions, decrypt_partition, sha256_ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--key", required=True, help="32 hex chars (16-byte AES key)")
    ap.add_argument("--out", help="directory to write <name>.plaintext.bin files")
    ap.add_argument("--verify-only", action="store_true", help="check SHA-256 without writing")
    a = ap.parse_args()

    key = bytes.fromhex(a.key)
    if len(key) != 16:
        ap.error("key must be 16 bytes (32 hex chars)")
    fw = Path(a.firmware).read_bytes()
    parts = partitions(fw)
    out = Path(a.out) if a.out else None
    if out and not a.verify_only:
        out.mkdir(parents=True, exist_ok=True)

    ok = bad = plain_n = 0
    for p in parts:
        if not p["bytes"]:
            continue
        if p["flags"] == 2:
            data = fw[p["file_offset"]:p["file_offset"] + p["bytes"]]
            tag = "plaintext"
            plain_n += 1
        elif p["flags"] == 3:
            data = decrypt_partition(fw, p, key)
            good = sha256_ok(data, p)
            tag = "OK" if good else "SHA-256 MISMATCH"
            ok += good
            bad += not good
        else:
            tag = f"unknown flags {p['flags']}"
            data = fw[p["file_offset"]:p["file_offset"] + p["bytes"]]
        print(f"  {p['name']:12s} {p['bytes']:#010x}  {tag}")
        if out and not a.verify_only:
            (out / f"{p['name']}.plaintext.bin").write_bytes(data)

    print(f"\nencrypted partitions: {ok} verified, {bad} mismatched; {plain_n} plaintext copied.")
    if bad:
        print("=> KEY IS WRONG (or firmware/model mismatch). No valid decryption.")
        return 2
    print("=> key verified against every encrypted partition.")
    if out and not a.verify_only:
        print(f"Wrote plaintext partitions to {out}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
