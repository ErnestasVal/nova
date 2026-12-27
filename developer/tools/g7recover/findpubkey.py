#!/usr/bin/env python3
"""Offline: find the firmware's ECDSA P-256 update-verification public key in the decrypted program.

Gate 2: NOVA defeats the GX80 update check by swapping this public key in live RAM with its own, so the
unchanged verifier accepts a package signed with the project's private key. To do that on the G7 we must
first know WHERE the G7 keeps its verify key and in WHAT layout.

Method (parallels keyfind): a P-256 public key is a point (X,Y) on the curve, which almost no random 64
bytes are. So:
  stage 1 (cheap): slide a 64-byte window over the decrypted program; keep only windows that are a valid
                   curve point, testing both little- and big-endian coordinate layouts.
  stage 2 (oracle): for each on-curve candidate, check whether it actually VERIFIES the stock firmware's
                    own directory signature (sig at file 0x220, extent file[0x2a0:0x2a0+0x4c+n*0x5c]).
                    Trying a few hash/signature endianness conventions. A verify is proof.

    python3 findpubkey.py --firmware G7___V22.bin --program decrypted_g7/program.plaintext.bin
"""
from __future__ import annotations

import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))

import argparse
import hashlib
import struct
import time
from pathlib import Path

# reuse the installer's pure-Python P-256 (curve params, point add/mul, extent)
_HERE = Path(__file__).resolve()
for _p in _HERE.parents:
    if (_p / "installer" / "project" / "gx80_sign.py").exists():
        _sys.path.insert(0, str(_p / "installer" / "project"))
        break
import gx80_sign as gs   # noqa: E402

P, N, A, GX, GY = gs.p, gs.n, gs.a, gs.Gx, gs.Gy
B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b   # P-256 b
PROGRAM_LINK_BASE = 0x20000   # GX80/G7 decrypted program is linked/mapped here (RAM = offset + base)


def on_curve(x: int, y: int) -> bool:
    if not (0 < x < P and 0 < y < P):
        return False
    return (y * y - (x * x % P * x + A * x + B)) % P == 0


def ecdsa_verify(X: int, Y: int, e: int, r: int, s: int) -> bool:
    if not (0 < r < N and 0 < s < N):
        return False
    w = pow(s, -1, N)
    pt = gs.add(gs.mul(e * w % N, (GX, GY)), gs.mul(r * w % N, (X, Y)))
    return pt is not None and pt[0] % N == r


def verify_conventions(X: int, Y: int, ext: bytes, sig: bytes):
    """Return the name of the first (hash-endian, sig-endian) convention under which (X,Y) verifies, else None."""
    h = hashlib.sha256(ext).digest()
    for he, hname in (("little", "e=LE"), ("big", "e=BE")):
        e = int.from_bytes(h, he)
        for se, sname in (("little", "sig=LE"), ("big", "sig=BE")):
            r = int.from_bytes(sig[:32], se)
            s = int.from_bytes(sig[32:], se)
            if ecdsa_verify(X, Y, e, r, s):
                return f"{hname},{sname}"
    return None


def scan(program: bytes, ext: bytes, sig: bytes, align: int = 4, progress=True):
    n = len(program) - 64 + 1
    oncurve = []
    verified = []
    t0 = last = time.time()
    for off in range(0, max(0, n), align):
        w = program[off:off + 64]
        for endian in ("little", "big"):
            x = int.from_bytes(w[:32], endian)
            y = int.from_bytes(w[32:], endian)
            if on_curve(x, y):
                ram = off + PROGRAM_LINK_BASE
                oncurve.append((off, ram, endian, x, y))
                conv = verify_conventions(x, y, ext, sig)
                tag = f"VERIFIES ({conv})" if conv else "on-curve, does NOT verify firmware sig"
                print(f"  off={off:#010x} RAM={ram:#010x} coord={endian}-endian  {tag}", flush=True)
                if conv:
                    verified.append((off, ram, endian, w, conv))
        if progress and time.time() - last > 3:
            print(f"  ...{off:#x}/{len(program):#x} scanned", file=_sys.stderr, flush=True)
            last = time.time()
    return oncurve, verified


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--firmware", required=True, help="stock UPD firmware (source of the signature + extent)")
    ap.add_argument("--program", required=True, help="decrypted program.plaintext.bin to search")
    ap.add_argument("--align", type=int, default=4, help="coordinate alignment to scan (default 4)")
    a = ap.parse_args()

    fw = Path(a.firmware).read_bytes()
    program = Path(a.program).read_bytes()
    n_parts = struct.unpack_from("<I", fw, 0x2e8)[0]
    ext = gs.extent(fw)                 # file[0x2a0 : 0x2a0 + 0x4c + n*0x5c]
    sig = bytes(fw[0x220:0x260])
    print(f"firmware         : {a.firmware}  (n={n_parts} partitions)")
    print(f"program          : {a.program}  ({len(program):,} bytes), link base {PROGRAM_LINK_BASE:#x}")
    print(f"extent           : 0x2a0..0x{0x2a0 + len(ext):x}  ({len(ext)} bytes)")
    print(f"signature @0x220 : {sig[:8].hex()}...  (64 bytes)")
    print("scanning for on-curve P-256 points that verify the firmware signature...\n")

    oncurve, verified = scan(program, ext, sig, align=a.align)
    print(f"\non-curve points: {len(oncurve)};  verifying the firmware signature: {len(verified)}")
    if verified:
        for off, ram, endian, w, conv in verified:
            X = int.from_bytes(w[:32], endian)
            Y = int.from_bytes(w[32:], endian)
            print("\n*** UPDATE-VERIFICATION PUBLIC KEY FOUND ***")
            print(f"  program offset : {off:#x}")
            print(f"  RAM address    : {ram:#010x}   (service 0x8000_0000+{ram:#x})")
            print(f"  coordinate form: {endian}-endian X||Y")
            print(f"  signing conv.  : {conv}")
            print(f"  X = {X:#066x}")
            print(f"  Y = {Y:#066x}")
            print(f"  64 raw bytes   : {w.hex()}")
        print("\nThis is the address a G7 live key-swap (gate 2) would overwrite, analogous to the GX80's "
              f"program 0x63b8d2 / RAM 0x65b8d2.")
        return 0
    if oncurve:
        print("\nFound on-curve point(s) but none verified the firmware signature with the tried conventions.")
        print("The key is likely present but the signing convention differs; inspect the candidates above.")
        return 0
    print("\nNo P-256 point found in this file. Try --program on loader3/postboot*, or --align 1.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
