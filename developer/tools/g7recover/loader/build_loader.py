#!/usr/bin/env python3
"""Build the G7 SD-boot loader from the GX80 v1.3 loader by re-encoding its six call targets to the
G7 addresses (all from developer/sdk/g7.h). Emits loader_g7.json for the installer's loader_json recipe.

The loader is the same 124-byte blob; only the branch targets change (it is injected at the same free
address 0x3f000 on both cameras). See README.md. Run from the repo root."""
from __future__ import annotations
import json, struct, sys
from pathlib import Path

BLOB_ADDR = 0x3f000
# G7 targets (verified in sdk/g7.h) and the hook.
G7 = {"fs_open": 0x2bf1cc, "fs_read": 0x2bf2d8, "fs_close": 0x2bf2ca,
      "dcache": 0x40d714, "icache": 0x40d828, "tail": 0x2addf0}
HOOK_ADDR = 0x2ae51e
HOOK_OLD  = "fff767fc"            # bl 0x2addf0 (the boot call we replace)
# call sites inside the blob: offset -> (kind, target)
SITES = {0x16: ("bl",  G7["fs_open"]), 0x26: ("bl",  G7["fs_read"]), 0x30: ("bl",  G7["fs_close"]),
         0x44: ("blx", G7["dcache"]),  0x48: ("blx", G7["icache"]),  0x5c: ("b",   G7["tail"])}


def enc_branch(pc: int, target: int, kind: str) -> bytes:
    """Encode a Thumb-2 BL / B.W / BLX(to ARM) at `pc` to `target`."""
    base = (target & ~1) if kind == "blx" else target
    off = base - (pc + 4)
    s = 1 if off < 0 else 0
    imm = off & 0x1FFFFFF
    I1 = (imm >> 23) & 1; I2 = (imm >> 22) & 1
    imm10 = (imm >> 12) & 0x3FF
    J1 = (1 - I1) ^ s; J2 = (1 - I2) ^ s
    hw1 = 0xF000 | (s << 10) | imm10
    if kind == "bl":
        hw2 = 0xD000 | (J1 << 13) | (J2 << 11) | ((imm >> 1) & 0x7FF)
    elif kind == "b":
        hw2 = 0x9000 | (J1 << 13) | (J2 << 11) | ((imm >> 1) & 0x7FF)
    elif kind == "blx":
        hw2 = 0xC000 | (J1 << 13) | (J2 << 11) | (((imm >> 2) & 0x3FF) << 1)
    else:
        raise ValueError(kind)
    return struct.pack("<HH", hw1, hw2)


def main() -> int:
    root = Path(__file__).resolve().parents[4]
    src = root / "installer/project/dist/fw13/loader_v6_v13.json"
    j = json.loads(src.read_text())
    assert j["blob_addr"] == BLOB_ADDR
    blob = bytearray.fromhex(j["blob"])
    for off, (kind, tgt) in SITES.items():
        blob[off:off + 4] = enc_branch(BLOB_ADDR + off, tgt, kind)
    out = {
        "blob_addr": BLOB_ADDR,
        "blob": bytes(blob).hex(),
        "hooks": [{"addr": hex(HOOK_ADDR), "old": HOOK_OLD,
                   "new": enc_branch(HOOK_ADDR, BLOB_ADDR, "bl").hex()}],
        "load_addr": j["load_addr"],
        "max_len": j["max_len"],
    }
    dst = Path(__file__).resolve().parent / "loader_g7.json"
    dst.write_text(json.dumps(out, indent=1) + "\n")
    print("wrote", dst)
    print("hook", hex(HOOK_ADDR), HOOK_OLD, "->", out["hooks"][0]["new"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
