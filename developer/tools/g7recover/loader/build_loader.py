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
MAXLEN_INSN = 0x22         # blob offset of "mov.w r2, #0x100000" (the fs_read length)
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


def enc_mov_w(rd: int, value: int) -> bytes:
    """Thumb-2 MOV.W rd, #value (T2, modified immediate): only the rotated-8-bit-constant form."""
    for rot in range(8, 32):
        imm8 = ((value << rot) | (value >> (32 - rot))) & 0xFFFFFFFF   # rotate left = undo ror
        if imm8 < 0x100 and imm8 & 0x80:
            i, imm3, a = rot >> 4, (rot >> 1) & 7, rot & 1
            hw1 = 0xF04F | (i << 10)
            hw2 = (imm3 << 12) | (rd << 8) | (a << 7) | (imm8 & 0x7F)
            return struct.pack("<HH", hw1, hw2)
    raise ValueError(f"{value:#x} is not a MOV.W modified immediate (use a power-of-two-ish size)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--max-len", type=lambda s: int(s, 0), default=0x100000,
                    help="bytes the loader may read (re-encodes the blob's fs_read length). Must keep "
                         "[load_addr, load_addr+max_len) clear of the blob at 0x3f000.")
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
    if a.load_addr < BLOB_ADDR + 0x200 and a.load_addr + a.max_len > BLOB_ADDR:
        print(f"refusing: [{a.load_addr:#x}, +{a.max_len:#x}) overlaps the loader blob/status at {BLOB_ADDR:#x}",
              file=sys.stderr); return 2
    assert bytes(blob[MAXLEN_INSN:MAXLEN_INSN + 4]) == enc_mov_w(2, 0x100000), "unexpected fs_read length insn"
    blob[MAXLEN_INSN:MAXLEN_INSN + 4] = enc_mov_w(2, a.max_len)
    out = {
        "blob_addr": BLOB_ADDR,
        "blob": bytes(blob).hex(),
        "hooks": [{"addr": hex(HOOK_ADDR), "old": HOOK_OLD,
                   "new": enc_branch(HOOK_ADDR, BLOB_ADDR, "bl").hex()}],
        "load_addr": a.load_addr,
        "max_len": a.max_len,
        "_WARNING": ("NOT FLASH-READY. 0x3d000 (gap 0x3c518..0x3f000) is validated STATICALLY only: not a startup "
                     "copy/zero target, no code pointers into it, same layout as the GX80 loader area. Service-mode "
                     "reads below 0x4c0000 hang, so it cannot be checked live. Flashing needs the owner's go-ahead.")
                    if a.load_addr == 0x3d000 else
                    "load_addr must be free RAM confirmed across live-view/record/playback, not just "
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
