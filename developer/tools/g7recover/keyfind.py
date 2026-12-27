#!/usr/bin/env python3
"""Offline: find a Lumix model's 5-round AES-128 content key in a RAM dump (or any blob).

This is the "fwkeyfind" step. The key is a 16-byte constant somewhere in the camera's
program image in RAM; ramdump.py captures that RAM, and this tool slides a 16-byte window
over the dump and decrypt-tests each window against the *stock firmware file*:

  stage 1 (fast screen): decrypt only the first block of the 'program' partition and check
                         it looks like an ARM reset vector (ldr pc, cond=AL) -- the form on
                         every known Lumix body (e.g. G80: 70 f0 9f e5 = ldr pc,[pc,#0x70]).
  stage 2 (oracle)     : for a window that passes, decrypt the whole 'program' partition and
                         require its SHA-256 to equal the value stored in the firmware header.

A SHA-256 match is proof: that window is the key. The firmware file is the oracle, so no
knowledge of the key's RAM address is required.

    python3 keyfind.py --firmware G7___V22.bin --dump g7_ram.bin
    python3 keyfind.py --firmware G7___V22.bin --dump g7_ram.bin --screen none   # exhaustive
    python3 keyfind.py --selftest                                                # no files needed
"""
from __future__ import annotations

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))

import argparse
import struct
import sys
import time
from pathlib import Path

from _common import aes5, partitions, encrypted_code_partition, sha256_ok

_Codec = aes5._Codec


def _mk_screen(spec: str, expect_prefix: bytes | None):
    if expect_prefix is not None:
        n = len(expect_prefix)
        return lambda blk: blk[:n] == expect_prefix
    if spec == "none":
        return None
    if spec == "ldrpc":
        def s(blk):
            w = struct.unpack_from("<I", blk, 0)[0]
            return (w & 0xFFFFF000) == 0xE59FF000     # ldr pc,[pc,#imm], cond AL
        return s
    if spec == "branch":
        return lambda blk: (struct.unpack_from("<I", blk, 0)[0] >> 24) == 0xEA   # b <reset>, cond AL
    if spec == "arm":
        def s(blk):
            w = struct.unpack_from("<I", blk, 0)[0]
            return (w & 0xFFFFF000) == 0xE59FF000 or (w >> 24) == 0xEA
        return s
    raise ValueError(f"unknown screen {spec!r}")


def scan(firmware: bytes, blob: bytes, *, part_name="program", screen_spec="ldrpc",
         expect_prefix=None, align=4, progress=True):
    parts = partitions(firmware)
    part = encrypted_code_partition(parts, part_name)
    ct_full = firmware[part["file_offset"]:part["file_offset"] + part["bytes"]]
    ct0 = ct_full[:16]
    iv = bytes.fromhex(part["iv"])
    screen = _mk_screen(screen_spec, expect_prefix)

    hits = []
    n = len(blob) - 16 + 1
    screened = 0
    t0 = time.time()
    last = t0
    for off in range(0, max(0, n), align):
        key = blob[off:off + 16]
        codec = _Codec(key, 5)
        if screen is not None:
            blk = codec.dec_cbc(ct0, iv)
            if not screen(blk):
                continue
        screened += 1
        plain = codec.dec_cbc(ct_full, iv)
        if sha256_ok(plain, part):
            hits.append((off, key.hex()))
            print(f"  *** KEY FOUND at dump offset {off:#x}: {key.hex()} ***", flush=True)
        if progress and time.time() - last > 3:
            done = off + align
            rate = done / max(1e-6, time.time() - t0)
            print(f"  ...{done:#x}/{len(blob):#x} scanned, {screened} passed screen, "
                  f"{rate/1e6:.2f} MB/s", file=sys.stderr, flush=True)
            last = time.time()
    return hits, screened


def _selftest() -> int:
    """Build a tiny synthetic 'firmware' with a known key, hide the key in a blob, and recover it."""
    import hashlib
    key = bytes.fromhex("0f1e2d3c4b5a69788796a5b4c3d2e1f0")
    iv = bytes.fromhex("00112233445566778899aabbccddeeff")
    # plaintext program that starts with an ARM 'ldr pc,[pc,#0x18]' reset vector (e59ff018)
    plain = struct.pack("<I", 0xE59FF018) + b"NOVA g7recover selftest program image padding...."
    plain += b"\x00" * ((-len(plain)) % 16)
    ct = aes5.cbc(plain, key, iv, encrypt=True)
    sha = hashlib.sha256(plain).hexdigest()
    # Assemble a minimal UPD the _common parser accepts, with one 'program' partition.
    fw = _fake_upd(ct, iv, sha)
    blob = b"\xaa" * 4096 + key + b"\x55" * 4096          # key hidden at a 4-aligned offset
    hits, screened = scan(fw, blob, screen_spec="ldrpc", align=1, progress=False)
    ok = len(hits) == 1 and hits[0][1] == key.hex()
    print(f"selftest: screened={screened} hits={hits} -> {'PASS' if ok else 'FAIL'}")
    # negative control: wrong-length / absent key must not match
    hits2, _ = scan(fw, b"\x00" * 8192, screen_spec="ldrpc", align=1, progress=False)
    ok = ok and not hits2
    print(f"selftest negative: hits={hits2} -> {'PASS' if not hits2 else 'FAIL'}")
    return 0 if ok else 1


def _fake_upd(ct: bytes, iv: bytes, sha_hex: str, model=b"G7") -> bytes:
    """Smallest UPD the installer's records() + _common.partitions() will parse: 1 program partition."""
    import zlib
    count = 1
    dir_end = 0x2EC + count * 0x5C
    body_start = max(((dir_end + 15) // 16) * 16, 0x600)   # records() requires total length >= 0x600
    buf = bytearray(body_start + len(ct))
    buf[0:4] = b"UPD\x00"
    struct.pack_into("<II", buf, 4, 512, 512)
    buf[12:12 + len(model)] = model
    buf[0x200:0x20C] = b"panasonic\x00\x00\x00"
    struct.pack_into("<I", buf, 0x2E8, count)
    # directory entry 0
    at = 0x2EC
    name = b"program".ljust(12, b"\x00")
    rel = body_start - 512
    struct.pack_into("<12s4I", buf, at, name, rel, len(ct), 0, 3)
    buf[at + 0x1C:at + 0x3C] = bytes.fromhex(sha_hex)  # field32 slot holds the plaintext SHA-256
    buf[at + 0x3C:at + 0x4C] = iv                       # field16 slot == per-partition IV
    buf[at + 0x4C:at + 0x5C] = b"\x00" * 16             # reserved
    buf[body_start:body_start + len(ct)] = ct
    # header housekeeping the parser checks
    struct.pack_into("<I", buf, 0x3C, len(buf) - 512)
    buf[0x2A0:0x2E0] = buf[0x00:0x40]                 # repeated header
    struct.pack_into("<I", buf, 0x40, zlib.crc32(bytes(buf[512:])) & 0xFFFFFFFF)
    return bytes(buf)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--firmware", help="stock Lumix firmware file (the oracle)")
    ap.add_argument("--dump", help="RAM dump / blob to search for the key")
    ap.add_argument("--partition", default="program", help="encrypted partition used as oracle (default program)")
    ap.add_argument("--screen", default="ldrpc", choices=["ldrpc", "branch", "arm", "none"],
                    help="stage-1 fast filter (default ldrpc: ARM reset vector)")
    ap.add_argument("--expect-prefix", help="hex: require decrypted program to start with these bytes (overrides --screen)")
    ap.add_argument("--align", type=int, default=4, help="candidate-key byte alignment (default 4; use 1 for exhaustive)")
    ap.add_argument("--selftest", action="store_true", help="run the built-in self-test and exit (no files needed)")
    a = ap.parse_args()

    if a.selftest:
        return _selftest()
    if not (a.firmware and a.dump):
        ap.error("--firmware and --dump are required (or use --selftest)")

    fw = Path(a.firmware).read_bytes()
    blob = Path(a.dump).read_bytes()
    prefix = bytes.fromhex(a.expect_prefix) if a.expect_prefix else None
    print(f"oracle partition : {a.partition}")
    print(f"dump             : {a.dump} ({len(blob):,} bytes), align={a.align}, screen={a.screen}")
    t0 = time.time()
    hits, screened = scan(fw, blob, part_name=a.partition, screen_spec=a.screen,
                          expect_prefix=prefix, align=a.align)
    dt = time.time() - t0
    print(f"\ndone in {dt:.1f}s; {screened} window(s) passed the screen.")
    if hits:
        print(f"RECOVERED KEY(S): {[h[1] for h in hits]}")
        print("Next: python3 fwdecrypt.py --firmware <fw> --key <hex> --out <dir>")
        return 0
    print("No key found. If you are sure the key is in this dump, try: --screen none (exhaustive, slow), "
          "--align 1, or a --dump that covers more of the program RAM region.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
