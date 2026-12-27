#!/usr/bin/env python3
"""Build and verify the three G7 NOVA update packages (A1 of the installer wiring).

Produces, from Panasonic's official G7 firmware (G7___V22.bin) + the recovered G7 content key, the same three
packages the installer builds for the GX80, but for the DMC-G7:

  identical  official content, project signature            -> Remove NOVA / rehearsal
  key        + project public key at the verify-key slot    -> update 1 (RAM-key route)
  loader6    + project key + the SD-loader blob and hook     -> update 2 (the installed state)

It reuses the installer's own codec and rebuilder (gx80inst.aes5 / gx80inst.rebuild, now key/model-parameterised)
and the project signer (installer/project/gx80_sign.py), so the bytes are produced exactly as the installer would.
Each package is then VERIFIED: signature valid under the project key, UPD directory re-parses, the header version
is bumped in both header copies, the outer CRC matches, and -- by decrypting the rebuilt program -- every recipe
patch landed at the right offset over the expected original bytes.

Nothing here touches a camera. Outputs are large (73 MB each); write them under --out (default: a scratch dir) and
feed the printed SHA-256 into the G7 targets.json entry (A3). The packages themselves are rebuilt locally by the
installer from the owner's own official file, so they are not committed.

Usage:
  python3 mkpackages_g7.py --official /path/to/G7___V22.bin --out /tmp/g7pkg
"""
import argparse
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[3]                       # .../nova
INST = REPO / "installer"
PROJ = INST / "project"
for p in (str(INST), str(PROJ)):
    if p not in sys.path:
        sys.path.insert(0, p)

from gx80inst import aes5, rebuild as rb      # noqa: E402
import gx80_sign                              # noqa: E402  (installer/project/gx80_sign.py)

# ---- G7 constants (all verified elsewhere in this toolkit) ---------------------------------------------------
G7_KEY = bytes.fromhex("2d4d53908b679072590d59c3b758c680")   # decrypted_g7/KEY.txt (18/18 partitions)
G7_MODEL = b"G7"
LINK_BASE = 0x20000                                           # program load/link base
PUBKEY_OFF = 0x602846                                         # verify public key slot, program offset (RAM 0x622846)
HDR_BUMP = [(0x1c, 0x20, 0x21), (0x2bc, 0x20, 0x21)]          # version 2.20 -> 2.21, header + its signed copy
LOADER_JSON = REPO / "developer/tools/g7recover/loader/loader_g7.json"


def load_project_pubkey_le() -> bytes:
    kf = json.loads((PROJ / "keys/gx80_custom_p256.json").read_text())
    d = int(kf["d"], 16)
    pub = gx80_sign.pub_le(d)
    tj = json.loads((INST / "data/targets.json").read_text())
    want = tj["project_key"]["public_key_le"]
    if pub.hex() != want:
        raise SystemExit(f"project key mismatch: derived {pub.hex()[:16]}... != targets.json {want[:16]}...")
    return pub, d


def recipes(pub_le: bytes):
    loader = json.loads(LOADER_JSON.read_text())
    if loader.get("load_addr", 0) == 0:
        raise SystemExit("loader_g7.json load_addr is 0 (non-flashable placeholder) -- resolve it before building")
    blob = bytes.fromhex(loader["blob"])
    blob_off = loader["blob_addr"] - LINK_BASE
    hooks = []
    for hk in loader["hooks"]:
        addr = int(hk["addr"], 16) if isinstance(hk["addr"], str) else hk["addr"]
        hooks.append((addr - LINK_BASE, bytes.fromhex(hk["new"]), bytes.fromhex(hk["old"])))
    pubkey_patch = (PUBKEY_OFF, pub_le)
    return {
        "identical": ({}, []),
        "key": ({"program": [pubkey_patch]}, []),
        "loader6": ({"program": [(blob_off, blob)] + [(o, n) for (o, n, _) in hooks] + [pubkey_patch]},
                    [("hook orig", o, old) for (o, _, old) in hooks]),
    }


def build_one(name, patches, firmware, d, pub_le, out_dir):
    rebuilt = bytearray(rb.rebuild(firmware, patches, key=G7_KEY, model=G7_MODEL))
    for off, old, new in HDR_BUMP:
        if rebuilt[off] != old:
            raise SystemExit(f"{name}: header byte {off:#x} is {rebuilt[off]:#x}, expected {old:#x}")
        rebuilt[off] = new
    ext = gx80_sign.extent(rebuilt)
    sig = gx80_sign.sign(d, ext)
    if not gx80_sign.verify(pub_le, ext, sig):
        raise SystemExit(f"{name}: signature did not verify")
    rebuilt[0x220:0x260] = sig
    struct.pack_into("<I", rebuilt, 0x40, zlib.crc32(bytes(rebuilt[0x200:])) & 0xFFFFFFFF)
    out = out_dir / f"g7_v22_{name}_v221_signed.bin"
    out.write_bytes(rebuilt)
    return out, bytes(rebuilt)


def verify_one(name, data, orig_checks, pub_le, official):
    probs = []
    if data[:4] != b"UPD\0" or data[0x0c:0x0e] != G7_MODEL:
        probs.append("UPD/model marker")
    if zlib.crc32(data[0x200:]) & 0xFFFFFFFF != struct.unpack_from("<I", data, 0x40)[0]:
        probs.append("outer CRC")
    if not gx80_sign.verify(pub_le, gx80_sign.extent(data), bytes(data[0x220:0x260])):
        probs.append("signature")
    for off, _, new in HDR_BUMP:
        if data[off] != new:
            probs.append(f"header bump {off:#x}")
    try:
        recs = {r["name"]: r for r in rb.records(data, G7_MODEL)}
    except Exception as e:
        return [f"directory re-parse: {e}"]
    # decrypt the rebuilt program and check every recipe patch landed, over the expected original bytes
    prog = recs["program"]
    raw = data[prog["file_offset"]:prog["file_offset"] + prog["bytes"]]
    plain = aes5.cbc(raw, G7_KEY, bytes.fromhex(prog["field16"]), encrypt=False)
    oprog = official[prog["file_offset"]:prog["file_offset"] + prog["bytes"]]
    oplain = aes5.cbc(oprog, G7_KEY, bytes.fromhex(prog["field16"]), encrypt=False)
    if name in ("key", "loader6"):
        if plain[PUBKEY_OFF:PUBKEY_OFF + 64] != pub_le:
            probs.append("pubkey not placed")
    if name == "loader6":
        for label, off, old in orig_checks:
            if oplain[off:off + len(old)] != old:
                probs.append(f"{label}: official bytes at {off:#x} are {oplain[off:off+len(old)].hex()}, expected {old.hex()}")
    if name == "identical":
        if plain != oplain:
            probs.append("identical program differs from official plaintext")
    return probs


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--official", default=str(REPO / "G7___V22.bin"))
    ap.add_argument("--out", default=None, help="output dir (default: a scratch dir next to the official file)")
    a = ap.parse_args()
    official = Path(a.official).read_bytes()
    if official[:4] != b"UPD\0" or official[12:14] != G7_MODEL:
        raise SystemExit("--official is not a G7 UPD file")
    out_dir = Path(a.out) if a.out else (Path(a.official).parent / "g7_packages")
    out_dir.mkdir(parents=True, exist_ok=True)
    pub_le, d = load_project_pubkey_le()
    print(f"official G7___V22.bin: {len(official)} bytes, sha256 {hashlib.sha256(official).hexdigest()}")
    print(f"project pubkey: {pub_le.hex()[:24]}...  out: {out_dir}\n")
    man = {}
    for name, (patches, checks) in recipes(pub_le).items():
        out, data = build_one(name, patches, official, d, pub_le, out_dir)
        sha = hashlib.sha256(data).hexdigest()
        probs = verify_one(name, data, checks, pub_le, official)
        man[name] = {"file": out.name, "sha256": sha, "size": len(data)}
        status = "OK" if not probs else "FAIL: " + "; ".join(probs)
        print(f"{name:9} {out.name}  {len(data)} B  sha256 {sha}\n          verify: {status}")
    (out_dir / "MANIFEST.json").write_text(json.dumps(man, indent=2))
    print(f"\nmanifest: {out_dir / 'MANIFEST.json'}  (feed these SHA-256 into the G7 targets.json)")


if __name__ == "__main__":
    main()
