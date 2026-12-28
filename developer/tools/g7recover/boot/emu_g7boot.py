#!/usr/bin/env python3
"""Emulate the G7 bootstrap (GX80LDR.BIN) with Unicorn, firmware calls answered in Python. No camera involved.

NEW design (BOOTSTRAP-DEBUG.md): g7boot_entry does everything SYNCHRONOUSLY in the boot thread -- restore_sites, then
load NOVA with fs_read into the free program tail (0x7a3000, not pool blocks), relocate, verify the checksum, and call
NOVA's entry. No bootstrap task, no pools, no fs_write (it faults from a task on the G7; the loader/boot thread is the
only place the firmware fs works). This emulates that single synchronous call and checks:
  1 normal boot: NOVA's main block == a real ld.lld link at the tail addresses (byte for byte), main BSS + both far
    segments zero-filled (the tail is pre-filled with garbage), NOVA's entry called once with r0 = 0x3f100
  2 warm restart: hook sites branching into the veneer area restored to their original bytes, a foreign branch left
    alone, the veneers cleared; still loads
  3 corrupted NOVAG7.BIN: refused by the checksum, NOVA's entry never called
  4 no NOVAG7.BIN on the card: refused, NOVA's entry never called

    python3 emu_g7boot.py out/g7          (after build_g7.sh)
"""
import os
import struct
import sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_R0, UC_ARM_REG_R1, \
    UC_ARM_REG_R2, UC_ARM_REG_R3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "port"))
import verify_reloc  # noqa: E402

LOAD = 0x3c800
VENEER = 0x3ef00
TAIL_BASE = 0x7a3000                    # load_nova_sync: main, then far, then scratch, 64 B aligned, in the tail
STOP = 0x00100000                       # sentinel return address (mapped, never real code)
FW = {  # G7 addresses (src/g7_addr.h, sdk/g7.h) that load_nova_sync may call -> name
    0x2bf1cc: "fs_open", 0x2bf2d8: "fs_read", 0x2bf2ca: "fs_close", 0x40d714: "dcache_clean",
}
SITES = [  # (site, original bytes) = g7boot.c SITES
    (0xf0812, bytes([0x0c, 0xf0, 0xfd, 0xfe])), (0x2c9016, bytes([0xff, 0xf7, 0x38, 0xfe])),
    (0x872690, bytes([0x40, 0x4a, 0x70, 0xb5])), (0xd86c0, bytes([0xda, 0xf0, 0x6f, 0xff])),
    (0x867f28, bytes([0x71, 0xf4, 0x0a, 0xf4])), (0x8693da, bytes([0x70, 0xf4, 0xb1, 0xf1]))]


def enc_bl(at, to, link=True):
    off = (to & ~1) - (at + 4)
    o = off & 0x1FFFFFF
    s = (o >> 24) & 1; i1 = (o >> 23) & 1; i2 = (o >> 22) & 1
    h1 = 0xF000 | (s << 10) | ((o >> 12) & 0x3FF)
    h2 = (0xD000 if link else 0x9000) | (((~(i1 ^ s)) & 1) << 13) | (((~(i2 ^ s)) & 1) << 11) | ((o >> 1) & 0x7FF)
    return struct.pack("<HH", h1, h2)


def syms(path):
    out = {}
    for line in open(path):
        p = line.split()
        if len(p) == 3:
            out[p[2]] = int(p[0], 16)
    return out


class Run:
    def __init__(self, outdir, novabin, warm=False):
        self.boot = open(os.path.join(outdir, "GX80LDR.BIN"), "rb").read()
        self.sym = syms(os.path.join(outdir, "g7boot.sym"))
        self.nova = novabin
        self.mu = mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.mem_map(0, 0x1000000)                            # covers LOAD, the hook sites, and the tail (0x7a3000)
        mu.mem_write(LOAD, self.boot)
        for a, o in SITES:
            mu.mem_write(a, o)
        if warm:                                            # a previous NOVA's patches + veneers
            for i, (a, o) in enumerate(SITES[:5]):
                v = VENEER + 8 * i
                mu.mem_write(v, struct.pack("<II", 0xF000F8DF, 0x02800001))
                mu.mem_write(a, enc_bl(a, v, link=(a != 0x872690)))
            self.foreign = SITES[5][0]                      # a bl that is not ours: must stay as it is
            mu.mem_write(self.foreign, enc_bl(self.foreign, 0x100000))
        # pre-fill the tail with garbage so the BSS zero-fill is actually tested
        mu.mem_write(TAIL_BASE, b"\xaa" * 0x7d000)
        self.files, self.entry_calls = {}, []
        # NOVA's entry is at TAIL_BASE + header entry offset (known up front; the tail base is fixed)
        self.nova_entry = (TAIL_BASE + (struct.unpack_from("<I", novabin, 0x1c)[0] & ~1)) if novabin else None
        mu.hook_add(UC_HOOK_CODE, self.hook)
        self.stop_reason = None

    def ret(self, r0=0):
        mu = self.mu
        mu.reg_write(UC_ARM_REG_R0, r0 & 0xFFFFFFFF)
        mu.reg_write(UC_ARM_REG_PC, mu.reg_read(UC_ARM_REG_LR))   # unicorn keeps Thumb state from bit 0

    def hook(self, mu, addr, size, _):
        a = addr & ~1
        if a == STOP & ~1:
            self.stop_reason = "returned"; mu.emu_stop(); return
        if self.nova_entry is not None and a == self.nova_entry & ~1:
            self.entry_calls.append(mu.reg_read(UC_ARM_REG_R0)); self.ret(7); return
        if a == self.sym["g7b_icache_all"] & ~1:
            self.ret(0); return
        name = FW.get(a)
        if not name:
            return
        r = [mu.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
        if name == "fs_open":
            path = mu.mem_read(r[1], 40).split(b"\0")[0].decode()
            if path.upper().endswith("NOVAG7.BIN") and self.nova is not None:
                self.files[r[0]] = 0; self.ret(0)
            else:
                self.ret(1)                                 # no file (or the log, which the new bootstrap never writes)
        elif name == "fs_read":
            pos = self.files.get(r[0])
            data = self.nova[pos:pos + r[2]] if pos is not None else b""
            mu.mem_write(r[1], data); self.files[r[0]] = pos + len(data); self.ret(len(data))
        elif name == "fs_close":
            self.files.pop(r[0], None); self.ret(0)
        elif name == "dcache_clean":
            self.ret(0)

    def state(self):
        v = struct.unpack("<11I", self.mu.mem_read(self.sym["g7boot_st"], 44))
        return dict(zip(("magic", "step", "why", "restored", "main", "far", "scr", "entry_ret", "nrel", "t_task", "t_done"), v))

    def run(self):
        mu = self.mu
        mu.reg_write(UC_ARM_REG_SP, 0x3f000 - 0x100); mu.reg_write(UC_ARM_REG_R0, 0x3f100)
        mu.reg_write(UC_ARM_REG_LR, STOP | 1)
        self.stop_reason = None
        mu.emu_start((LOAD + 8) | 1, 0xFFFFFFFF, count=20_000_000)   # g7boot_entry does the whole load synchronously
        return self.state()


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
    return cond


def main():
    outdir = sys.argv[1]
    nova = open(os.path.join(outdir, "NOVAG7.BIN"), "rb").read()
    hs, fsz, msz, far, scr = struct.unpack_from("<5I", nova, 4)
    m = TAIL_BASE
    fb = (m + msz + 63) & ~63
    sb = (fb + far + 63) & ~63
    ok = True

    print("1 normal boot (synchronous load into the program tail)")
    r = Run(outdir, nova); st = r.run()
    img = bytes(r.mu.mem_read(m, fsz))
    real = verify_reloc.real_link(outdir, m, fb, sb)
    diff = sum(sum(1 for x, y in zip(img[o:o + len(d)], d) if x != y) for o, d in real.items())
    ok &= check("step = STARTED", st["step"] == 7, f"step {st['step']:#x}")
    ok &= check("block addresses in the tail", st["main"] == m and st["far"] == fb and st["scr"] == sb,
                f"main {st['main']:#x} far {st['far']:#x} scr {st['scr']:#x}")
    ok &= check("main block == real link at the tail addresses", diff == 0, f"{diff} B differ")
    ok &= check("main BSS zero", bytes(r.mu.mem_read(m + fsz, msz - fsz)) == bytes(msz - fsz))
    ok &= check("far segment zero", bytes(r.mu.mem_read(fb, far)) == bytes(far))
    ok &= check("scratch segment zero", bytes(r.mu.mem_read(sb, scr)) == bytes(scr))
    ok &= check("NOVA entry called once with r0 = 0x3f100", r.entry_calls == [0x3f100], str([hex(x) for x in r.entry_calls]))
    ok &= check("segments 64-aligned", m % 64 == 0 and fb % 64 == 0 and sb % 64 == 0)
    ok &= check("stock sites untouched", all(bytes(r.mu.mem_read(a, 4)) == o for a, o in SITES))
    ok &= check("fits the tail", sb + scr <= 0x820000, f"end {sb + scr:#x}")

    print("2 warm restart (patched sites + veneers left by a previous NOVA)")
    r = Run(outdir, nova, warm=True); st = r.run()
    ok &= check("our 5 sites restored", all(bytes(r.mu.mem_read(a, 4)) == o for a, o in SITES[:5]) and st["restored"] == 5,
                f"restored {st['restored']}")
    ok &= check("foreign branch left alone", bytes(r.mu.mem_read(r.foreign, 4)) == enc_bl(r.foreign, 0x100000))
    ok &= check("veneers cleared", bytes(r.mu.mem_read(VENEER, 0x100)) == bytes(0x100))
    ok &= check("still loads", st["step"] == 7 and r.entry_calls == [0x3f100], f"step {st['step']:#x}")

    print("3 corrupted NOVAG7.BIN")
    bad = bytearray(nova); bad[hs + 0x1000] ^= 0x01
    r = Run(outdir, bytes(bad)); st = r.run()
    ok &= check("refused by checksum (step not STARTED)", st["step"] != 7, f"step {st['step']:#x}")
    ok &= check("NOVA entry not called", not r.entry_calls)

    print("4 no NOVAG7.BIN on the card")
    r = Run(outdir, None); st = r.run()
    ok &= check("refused, NOVA entry not called", st["step"] != 7 and not r.entry_calls, f"step {st['step']:#x}")

    print("emu_g7boot: " + ("ALL PASS" if ok else "FAILURES"))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
