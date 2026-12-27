#!/usr/bin/env python3
"""Build the G7 SD-boot loader from the GX80 v1.3 loader by re-encoding its six call targets to the
G7 addresses (all from developer/sdk/g7.h). Emits loader_g7.json for the installer's loader_json recipe.

The loader is the same 124-byte blob; only the branch targets change (it is injected at the same free
address 0x3f000 on both cameras). See README.md. Run from the repo root."""
from __future__ import annotations
import argparse, json, struct, sys
from pathlib import Path

BLOB_ADDR = 0x3f000
LOAD_ADDR_LITERAL = 0x74   # blob offset of the load_addr literal (ldr r6,[pc] target)
# GX80 uses load_addr 0x800000; that is INVALID on the G7 (0x820000+ is live firmware -- MEMMAP.md).
# The two large "free" regions also turned out to be UNSAFE buffer memory under static analysis:
#   0x1db0000 overlaps a configured image/DMA buffer (0x1e00000 + size); 0xf20000 is heavy config memory.
# No >=1 MB reserved gap is known yet. The only confirmed-safe region is the program tail
# 0x7a2ef4..0x820000 (~500 KiB, too small for full NOVA). See MEMMAP.md for how to resolve this.
# 0x7a3000 = the page-aligned start of the program tail 0x7a2ef4..0x820000. It was the one region thought safe,
# but in live view it holds non-image data (postboot2 bytes / zeros) and its readability changes over
# time (MEMMAP.md, 2026-12-27), so it is rejected too.
REJECT = {0x800000, 0x1db0000, 0xf20000, 0x7a3000}   # addresses proven unsafe on the G7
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
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--load-addr", type=lambda s: int(s, 0), required=True,
                    help="RAM base to load NOVA into. 0x800000 is INVALID on the G7; use a validated "
                         "free region (see MEMMAP.md). Candidates: 0x1db0000, 0xf20000.")
    a = ap.parse_args()
    if a.load_addr in REJECT:
        print(f"refusing: {a.load_addr:#x} is proven unsafe on the G7 (would brick). See MEMMAP.md.", file=sys.stderr)
        return 2
    if not (a.load_addr & 0xFFF) == 0:
        print("load_addr should be page-aligned", file=sys.stderr); return 2

    root = Path(__file__).resolve().parents[4]
    src = root / "installer/project/dist/fw13/loader_v6_v13.json"
    j = json.loads(src.read_text())
    assert j["blob_addr"] == BLOB_ADDR
    blob = bytearray.fromhex(j["blob"])
    for off, (kind, tgt) in SITES.items():
        blob[off:off + 4] = enc_branch(BLOB_ADDR + off, tgt, kind)
    struct.pack_into("<I", blob, LOAD_ADDR_LITERAL, a.load_addr)   # patch the load_addr literal in the blob
    out = {
        "blob_addr": BLOB_ADDR,
        "blob": bytes(blob).hex(),
        "hooks": [{"addr": hex(HOOK_ADDR), "old": HOOK_OLD,
                   "new": enc_branch(HOOK_ADDR, BLOB_ADDR, "bl").hex()}],
        "load_addr": a.load_addr,
        "max_len": j["max_len"],
        "_WARNING": "load_addr must be free RAM confirmed across live-view/record/playback, not just "
                    "service mode (see MEMMAP.md). Not flash-ready until that is done.",
    }
    dst = Path(__file__).resolve().parent / "loader_g7.json"
    dst.write_text(json.dumps(out, indent=1) + "\n")
    print("wrote", dst, "with load_addr", hex(a.load_addr))
    print("hook", hex(HOOK_ADDR), HOOK_OLD, "->", out["hooks"][0]["new"])
    print("WARNING:", out["_WARNING"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
