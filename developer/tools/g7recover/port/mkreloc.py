#!/usr/bin/env python3
"""Turn the G7 NOVA ELF (linked at virtual bases, --emit-relocs, -mno-movt) into NOVAG7.BIN for the gap bootstrap.

Segments (nova_g7.ld): main [0, _end) -> a pool-3 block; .far [0x40000000, __far_end) -> pool 4; .farscratch
[0x50000000, __fars_end) -> pool 11. Only main has file contents (text, data); the far blocks are zero-filled.

With -mno-movt every absolute reference to a NOVA symbol is an R_ARM_ABS32 word, and the word's own value tells which
segment it points into, so the table is just the list of word offsets. Branches (R_ARM_THM_CALL / THM_JUMP24) are
PC-relative and move with the code; they must stay inside main. Anything else is refused.

NOVAG7.BIN layout (little endian):
  0x00 magic 'NG71'   0x04 header size (48)   0x08 file size (bytes of main stored)   0x0c main size (incl. BSS)
  0x10 far size       0x14 scratch size       0x18 relocation count                   0x1c entry offset (Thumb)
  0x20 far virtual base 0x40000000           0x24 scratch virtual base 0x50000000    0x28 checksum   0x2c reserved 0
  then the main image (file size bytes), then the relocation offsets (u32 each).
  checksum = sum of all u32 words of image + table (mod 2^32) + 0x4e4f5641 ('NOVA'); the bootstrap verifies it.

    python3 mkreloc.py out/g7/nova_g7.elf out/g7/NOVAG7.BIN
"""
import struct
import sys

FAR_V, SCR_V = 0x40000000, 0x50000000
R_ARM_ABS32, R_ARM_THM_CALL, R_ARM_THM_JUMP24 = 2, 10, 30


def elf(path):
    d = open(path, "rb").read()
    assert d[:4] == b"\x7fELF" and d[4] == 1 and d[5] == 1, "ELF32 LE expected"
    shoff, = struct.unpack_from("<I", d, 0x20)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", d, 0x2E)
    secs = []
    for i in range(shnum):
        f = struct.unpack_from("<IIIIIIIIII", d, shoff + i * shentsize)
        secs.append(dict(name=f[0], type=f[1], flags=f[2], addr=f[3], off=f[4], size=f[5], link=f[6], info=f[7],
                         entsize=f[9]))
    sstr = secs[shstrndx]
    for s in secs:
        s["name"] = d[sstr["off"] + s["name"]:].split(b"\0", 1)[0].decode()
    return d, secs


def main():
    src, dst = sys.argv[1], sys.argv[2]
    d, secs = elf(src)
    symtab = next(s for s in secs if s["type"] == 2)
    strtab = secs[symtab["link"]]
    syms = []
    for i in range(symtab["size"] // 16):
        n, v, sz, info, oth, shndx = struct.unpack_from("<IIIBBH", d, symtab["off"] + i * 16)
        syms.append((d[strtab["off"] + n:].split(b"\0", 1)[0].decode(), v, shndx))
    named = {n: v for n, v, _ in syms if n}
    main_end, data_end = named["_end"], named["__data_end"]
    far_sz = named["__far_end"] - named["__far_start"]
    scr_sz = named["__fars_end"] - named["__fars_start"]
    assert named["__far_start"] == FAR_V and named["__fars_start"] == SCR_V, "far segments not at their virtual bases"

    def seg(v):
        if 0 <= v <= main_end:
            return 0
        if FAR_V <= v <= FAR_V + far_sz:
            return 1
        if SCR_V <= v <= SCR_V + scr_sz:
            return 2
        return None

    # main image: every allocated PROGBITS section below _end
    img = bytearray(data_end)
    for s in secs:
        if s["type"] == 1 and s["flags"] & 2 and s["addr"] < main_end and s["size"]:
            assert s["addr"] + s["size"] <= data_end, f"{s['name']} outside the stored image"
            img[s["addr"]:s["addr"] + s["size"]] = d[s["off"]:s["off"] + s["size"]]

    rel, counts, errors = [], {}, []
    for s in secs:
        if s["type"] != 9:                         # SHT_REL
            continue
        target = secs[s["info"]]
        if not (target["flags"] & 2) or target["addr"] >= main_end or target["type"] != 1:
            continue                               # relocations of non-loaded or far sections (NOLOAD has none)
        for i in range(s["size"] // 8):
            off, info = struct.unpack_from("<II", d, s["off"] + i * 8)
            typ, si = info & 0xFF, info >> 8
            name, sv, shndx = syms[si]
            counts[typ] = counts.get(typ, 0) + 1
            if typ == R_ARM_ABS32:
                w, = struct.unpack_from("<I", img, off)
                if seg(w) is None:
                    errors.append(f"ABS32 at {off:#x} -> {w:#x} ({name}) is outside every segment")
                elif shndx == 0xFFF1:              # SHN_ABS: an absolute value, not a NOVA address
                    errors.append(f"ABS32 at {off:#x} to absolute symbol {name}")
                else:
                    rel.append(off)
            elif typ in (R_ARM_THM_CALL, R_ARM_THM_JUMP24):
                if seg(sv & ~1) != 0:
                    errors.append(f"branch at {off:#x} to {name} {sv:#x} leaves the main block")
            else:
                errors.append(f"unsupported relocation type {typ} at {off:#x} ({name})")
    if errors:
        for e in errors[:30]:
            print("mkreloc: " + e)
        print(f"mkreloc: REFUSED ({len(errors)} problem(s))")
        return 2
    rel = sorted(set(rel))
    assert all(o % 4 == 0 for o in rel), "unaligned ABS32 site"
    table = b"".join(struct.pack("<I", o) for o in rel)
    if len(img) % 4:
        img += b"\0" * (4 - len(img) % 4)
    csum = (sum(struct.unpack("<%dI" % (len(img) // 4), img)) + sum(rel) + 0x4E4F5641) & 0xFFFFFFFF
    hdr = struct.pack("<4sIIIIIIIIIII", b"NG71", 48, len(img), main_end, far_sz, scr_sz, len(rel),
                      named["nova_entry"] | 1, FAR_V, SCR_V, csum, 0)
    open(dst, "wb").write(hdr + bytes(img) + table)
    print(f"mkreloc: {dst}: image {len(img)} B, main {main_end} B, far {far_sz} B, scratch {scr_sz} B, "
          f"{len(rel)} relocations, branches checked {counts.get(10, 0) + counts.get(30, 0)}, entry {named['nova_entry']:#x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
