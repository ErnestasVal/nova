#!/usr/bin/env python3
"""Prove the NOVAG7.BIN relocation table: relocate the base-0 image in Python exactly as the bootstrap does, link the
same objects with ld.lld at those bases for real, and require the two main images to be byte-identical.

    python3 verify_reloc.py out/g7  [main_base far_base scratch_base ...]   (default: several realistic pool addresses)
"""
import os
import struct
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mkreloc  # noqa: E402


def relocate(binfile, mb, fb, sb):
    d = open(binfile, "rb").read()
    magic, hs, fsz, msz, far, scr, nrel, entry, fv, sv, csum, _ = struct.unpack_from("<4sIIIIIIIIIII", d, 0)
    assert magic == b"NG71" and hs == 48
    img = bytearray(d[hs:hs + fsz])
    rel = struct.unpack_from("<%dI" % nrel, d, hs + fsz)
    assert (sum(struct.unpack("<%dI" % (fsz // 4), img)) + sum(rel) + 0x4E4F5641) & 0xFFFFFFFF == csum, "checksum"
    for o in rel:                                  # the bootstrap's loop: segment from the word's own value
        w, = struct.unpack_from("<I", img, o)
        if w >= sv:
            w += sb - sv
        elif w >= fv:
            w += fb - fv
        else:
            w += mb
        struct.pack_into("<I", img, o, w & 0xFFFFFFFF)
    return bytes(img), fsz


def real_link(outdir, mb, fb, sb):
    ld = open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "nova_g7.ld")).read()
    ld = ld.replace("SECTIONS { . = 0;", f"SECTIONS {{ . = {mb:#x};")
    ld = ld.replace(".far 0x40000000", f".far {fb:#x}").replace(".farscratch 0x50000000", f".farscratch {sb:#x}")
    with tempfile.TemporaryDirectory() as t:
        lds = os.path.join(t, "v.ld"); elf = os.path.join(t, "v.elf")
        open(lds, "w").write(ld)
        objs = sorted(os.path.join(outdir, "obj", f) for f in os.listdir(os.path.join(outdir, "obj")) if f.endswith(".o"))
        subprocess.run([shutil.which("ld.lld") or "ld.lld", "-T", lds, "--gc-sections", *objs, "-o", elf], check=True)
        d, secs = mkreloc.elf(elf)
        out = {}
        for s in secs:
            if s["type"] == 1 and s["flags"] & 2 and s["size"] and mb <= s["addr"] < mb + 0x100000:
                out[s["addr"] - mb] = d[s["off"]:s["off"] + s["size"]]
        return out


def main():
    outdir = sys.argv[1]
    bases = [tuple(int(x, 0) for x in sys.argv[i:i + 3]) for i in range(2, len(sys.argv), 3)] or [
        (0x027e0600, 0x02828000, 0x0289c000),      # inside pools 3 / 4 / 11 (realistic, 64-byte aligned)
        (0x027e05c0, 0x02827f40, 0x0289b5c0),
        (0x02800000, 0x02830040, 0x028a0080)]
    ok = True
    for mb, fb, sb in bases:
        img, fsz = relocate(os.path.join(outdir, "NOVAG7.BIN"), mb, fb, sb)
        secs = real_link(outdir, mb, fb, sb)
        diff = 0
        for off, data in secs.items():
            a = img[off:off + len(data)]
            diff += sum(1 for x, y in zip(a, data) if x != y) + abs(len(a) - len(data))
        print(f"verify_reloc: main {mb:#x} far {fb:#x} scratch {sb:#x}: {sum(len(v) for v in secs.values())} B compared, "
              f"{diff} byte(s) differ")
        ok &= diff == 0
    print("verify_reloc: " + ("OK" if ok else "FAILED"))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
