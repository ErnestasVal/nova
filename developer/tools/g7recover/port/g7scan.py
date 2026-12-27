#!/usr/bin/env python3
"""G7 build safety scan: refuse a G7 NOVA image that still contains a GX80-only firmware address.

NOVA patches firmware code at fixed addresses. On a G7, a GX80 hook site or GX80 RAM address would point into
unrelated G7 code or data, so a G7 image must not contain any of them. This scans every allocated section of the ELF
for 32-bit constants: aligned literal words and Thumb-2 movw/movt pairs (the two ways the compiler materialises an
address), and fails (exit 2) on any value in GX80_ONLY (Thumb bit ignored).

    python3 g7scan.py out/g7/nova_g7.elf
"""
import struct
import sys

# GX80 v1.2 hook sites, firmware functions and RAM variables NOVA uses, whose G7 values differ (g7_addr.h).
GX80_ONLY = {
    0x1651da, 0x164f82, 0xe6842, 0xe6844, 0xf7024, 0x182408, 0x3700f6,            # key / image-engine / touch hooks
    0x964408, 0x96440c, 0x2b583c, 0x970f78, 0x97249c, 0xd027a, 0x2b5780, 0x2b5b20,
    0x2b57ba, 0x972e5a, 0x972e68, 0x98b31e, 0x1b83a2, 0x434028, 0x2bd114,          # display ownership
    0x9721dc, 0x9721f0, 0x972532, 0x972546, 0x97264e, 0x97269a,
    0x33c68, 0x2ea1c, 0x2f244, 0x2da8a6, 0x317902, 0x2baaea, 0x2bac64, 0x2baf3a,   # kernel / fs
    0xbe23e, 0xbe240, 0x33c83a, 0x33dca8, 0x341302, 0x243c2e,                      # feat.c GX80-only patches
    0x01fc88bc, 0x01d004b4, 0x03c5b1f4, 0x01d6dbd4, 0x01d6dba0, 0x01d6dbaa,        # RAM
    0x03dc3058, 0x03dc3090, 0x03c0543c, 0x03c05bf0, 0x0564cd00, 0x059d0d00,
    0x01d93640, 0x01d761d8, 0x01d761dc, 0x03dfc1ac, 0x03dfce90, 0x03e035f0,
    0x01f5d0c8, 0x01f600c8, 0x01fc3bcc, 0x01d78682, 0x01d6fd78, 0x01d7ce21,
    0x0090a800, 0x007dd300,                                                        # GX80 journal / FAR
}


def sections(path):
    d = open(path, "rb").read()
    assert d[:4] == b"\x7fELF" and d[4] == 1, "32-bit ELF expected"
    shoff, = struct.unpack_from("<I", d, 0x20)
    shentsize, shnum = struct.unpack_from("<HH", d, 0x2E)
    for i in range(shnum):
        name, typ, flags, addr, off, size = struct.unpack_from("<IIIIII", d, shoff + i * shentsize)
        if typ == 1 and flags & 2 and size:        # PROGBITS, SHF_ALLOC
            yield addr, d[off:off + size]


def constants(base, data):
    for o in range(0, len(data) - 3, 4):           # literal words
        yield base + o, struct.unpack_from("<I", data, o)[0]
    movw = {}
    for o in range(0, len(data) - 3, 2):           # movw/movt pairs (same register, movt within 16 bytes after movw)
        h1, h2 = struct.unpack_from("<HH", data, o)
        if (h1 & 0xFBF0) in (0xF240, 0xF2C0) and not h2 & 0x8000:
            imm = ((h1 & 0xF) << 12) | (((h1 >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xFF)
            rd = (h2 >> 8) & 0xF
            if (h1 & 0xFBF0) == 0xF240:
                movw[o] = (rd, imm)
            else:
                for back in range(2, 18, 2):
                    w = movw.get(o - back)
                    if w and w[0] == rd:
                        yield base + o, (imm << 16) | w[1]
                        break


def main():
    bad = []
    for base, data in sections(sys.argv[1]):
        for at, v in constants(base, data):
            if (v & ~1) in GX80_ONLY or v in GX80_ONLY:
                bad.append((at, v))
    for at, v in bad[:40]:
        print(f"  GX80-only constant {v:#010x} at {at:#08x}")
    print(f"g7scan: {len(bad)} GX80-only constant(s)")
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
