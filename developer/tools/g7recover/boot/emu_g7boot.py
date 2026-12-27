#!/usr/bin/env python3
"""Emulate the G7 bootstrap (GX80LDR.BIN) with Unicorn, firmware calls answered in Python. No camera involved.

Runs the real bootstrap binary at 0x3c800 the way the SD loader calls it, then its boot task, and checks:
  1 normal boot: NOVA's main block == a real ld.lld link at the allocated addresses (byte for byte), main BSS and both far
    blocks zero-filled (pool memory is pre-filled with garbage), NOVA's entry called once with r0 = 0x3f100
  2 warm restart: hook sites branching into the veneer area are restored to their original bytes, a branch elsewhere
    is left alone, the veneers are cleared
  3 corrupted NOVAG7.BIN: refused by the checksum, blocks released, NOVA's entry never called
  4 a pool without the required free margin: refused before loading, nothing allocated is kept
  5 no NOVAG7.BIN on the card: refused, nothing allocated
  6 the camera never reaches live view: refused after 30 s, nothing allocated; G7BOOT.LOG written in every case

    python3 emu_g7boot.py out/g7          (after build_g7.sh)
"""
import os
import struct
import sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UcError
from unicorn.arm_const import (UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_CPSR)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "port"))
import verify_reloc  # noqa: E402

LOAD = 0x3c800
VENEER = 0x3ef00
STOP = 0x00100000                       # sentinel return address (mapped, never real code)
FW = {  # G7 addresses (src/g7_addr.h, sdk/g7.h) -> name
    0x2bf1cc: "fs_open", 0x2bf2d8: "fs_read", 0x2bf2ca: "fs_close", 0x339c8: "ref_mpl", 0x2e724: "pget_mpl",
    0x2ef4c: "rel_mpl", 0x2e244: "dly_tsk", 0x2bf316: "fs_write", 0x32348: "sys_ticks", 0x2c978: "acre_tsk", 0x40d714: "dcache_clean",
}
SITES = [  # (site, original bytes) = g7boot.c SITES
    (0xf0812, bytes([0x0c, 0xf0, 0xfd, 0xfe])), (0x2c9016, bytes([0xff, 0xf7, 0x38, 0xfe])),
    (0x872690, bytes([0x40, 0x4a, 0x70, 0xb5])), (0xd86c0, bytes([0xda, 0xf0, 0x6f, 0xff])),
    (0x867f28, bytes([0x71, 0xf4, 0x0a, 0xf4])), (0x8693da, bytes([0x70, 0xf4, 0xb1, 0xf1]))]
POOLS = {3: 0x027dfabc, 4: 0x02827ebc, 11: 0x0289b578}       # live pool bases (loader/MEMMAP.md)
FREE = {3: 0x442f4, 4: 0x1e70c, 11: 0x14398}                 # measured largest/lowest free (bytes)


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
    def __init__(self, outdir, novabin, free=FREE, warm=False, live=True):
        self.boot = open(os.path.join(outdir, "GX80LDR.BIN"), "rb").read()
        self.sym = syms(os.path.join(outdir, "g7boot.sym"))
        self.nova = novabin
        self.free = dict(free)
        self.mu = mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        for base, size in ((0, 0x1000000), (0x01b00000, 0x00200000), (0x02700000, 0x00300000), (0x03500000, 0x00100000)):
            mu.mem_map(base, size)
        if live:                                               # the live-view anchors (src/g7_addr.h, confirmed on the camera)
            mu.mem_write(0x01b6d8ec, struct.pack("<I", 1)); mu.mem_write(0x0355b18c, struct.pack("<I", 0x1a))
        self.ticks, self.log, self.logname = 1000, b"", None
        mu.mem_write(LOAD, self.boot)
        for a, o in SITES:
            mu.mem_write(a, o)
        if warm:                                               # a previous NOVA's patches + veneers
            for i, (a, o) in enumerate(SITES[:5]):
                v = VENEER + 8 * i
                mu.mem_write(v, struct.pack("<II", 0xF000F8DF, 0x02800001))
                mu.mem_write(a, enc_bl(a, v, link=(a != 0x872690)))
            self.foreign = SITES[5][0]                       # a bl that is not ours: must stay as it is
            mu.mem_write(self.foreign, enc_bl(self.foreign, 0x100000))
        for b in POOLS.values():
            mu.mem_write(b, b"\xaa" * 0x48400)               # garbage: the bootstrap must zero-fill
        self.files, self.task, self.entry_calls, self.alloc, self.released = {}, None, [], {}, []
        self.next_free = {p: b + 0x40 for p, b in POOLS.items()}
        self.nova_entry = None
        mu.hook_add(UC_HOOK_CODE, self.hook)
        self.stop_reason = None

    def ret(self, r0=0):
        mu = self.mu
        mu.reg_write(UC_ARM_REG_R0, r0 & 0xFFFFFFFF)
        lr = mu.reg_read(UC_ARM_REG_LR)
        mu.reg_write(UC_ARM_REG_PC, lr)                        # unicorn keeps Thumb state from bit 0

    def hook(self, mu, addr, size, _):
        a = addr & ~1
        if self.nova_entry is None and 3 in self.alloc and self.nova:     # NOVA's entry: known once the main block exists
            self.nova_entry = ((self.alloc[3][0] + 63) & ~63) + struct.unpack_from("<I", self.nova, 0x1c)[0]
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
            if path.upper().endswith("G7BOOT.LOG") and r[2] == 1:
                self.files[r[0]] = "log"; self.logname = path; self.log = b""; self.ret(0)
            elif path.upper().endswith("NOVAG7.BIN") and self.nova is not None:
                self.files[r[0]] = 0; self.ret(0)
            else:
                self.ret(1)
        elif name == "fs_read":
            pos = self.files.get(r[0], None)
            data = self.nova[pos:pos + r[2]] if pos is not None else b""
            mu.mem_write(r[1], data); self.files[r[0]] = pos + len(data); self.ret(len(data))
        elif name == "fs_write":
            assert self.files.get(r[0]) == "log", "write to a file other than the log"
            self.log += bytes(mu.mem_read(r[1], r[2])); self.ret(r[2])
        elif name == "fs_close":
            self.files.pop(r[0], None); self.ret(0)
        elif name == "ref_mpl":
            mu.mem_write(r[1], struct.pack("<III", 0, self.free[r[0]], self.free[r[0]])); self.ret(0)
        elif name == "pget_mpl":
            p = self.next_free[r[0]]; self.next_free[r[0]] += r[1]
            self.alloc[r[0]] = (p, r[1]); mu.mem_write(r[2], struct.pack("<I", p)); self.ret(0)
        elif name == "rel_mpl":
            self.released.append((r[0], r[1])); self.ret(0)
        elif name == "dly_tsk":
            st = self.state()
            if (st["step"] & 0x80 or st["step"] == 7) and r[0] == 1000:   # done (started or failed): the task idles
                self.stop_reason = "idle"; mu.emu_stop(); return
            self.ticks += r[0]; self.ret(0)
        elif name == "sys_ticks":
            self.ret(self.ticks)
        elif name == "acre_tsk":
            pk = struct.unpack("<6I", mu.mem_read(r[0], 24)); self.task = pk; self.ret(5)
        elif name == "dcache_clean":
            self.ret(0)

    def state(self):
        v = struct.unpack("<11I", self.mu.mem_read(self.sym["g7boot_st"], 44))
        return dict(zip(("magic", "step", "why", "restored", "main", "far", "scr", "entry_ret", "nrel", "t_task", "t_done"), v))

    def call(self, pc, sp, r0):
        mu = self.mu
        mu.reg_write(UC_ARM_REG_SP, sp); mu.reg_write(UC_ARM_REG_R0, r0); mu.reg_write(UC_ARM_REG_LR, STOP | 1)
        self.stop_reason = None
        mu.emu_start(pc | 1, 0xFFFFFFFF, count=20_000_000)

    def run(self):
        self.call(LOAD + 8, 0x3f000 - 0x100, 0x3f100)                 # the loader's call: load+9, r0 = status
        self.entry_ret = self.mu.reg_read(UC_ARM_REG_R0)
        assert self.task, "no task created"
        tskatr, exinf, fn, pri, stksz, stk = self.task
        self.call(fn, stk + stksz, exinf)
        return self.state()


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
    return cond


def main():
    outdir = sys.argv[1]
    nova = open(os.path.join(outdir, "NOVAG7.BIN"), "rb").read()
    hs, fsz, msz, far, scr = struct.unpack_from("<5I", nova, 4)
    ok = True

    print("1 normal boot")
    r = Run(outdir, nova); st = r.run()
    m = (r.alloc[3][0] + 63) & ~63; fb = (r.alloc[4][0] + 63) & ~63; sb = (r.alloc[11][0] + 63) & ~63
    img = bytes(r.mu.mem_read(m, fsz))
    real = verify_reloc.real_link(outdir, m, fb, sb)
    diff = sum(sum(1 for x, y in zip(img[o:o + len(d)], d) if x != y) for o, d in real.items())
    ok &= check("task step = STARTED, no failure", st["step"] == 7 and st["why"] == 0, f"step {st['step']:#x} why {st['why']}")
    ok &= check("main block == real link at the allocated addresses", diff == 0, f"main {m:#x} far {fb:#x} scr {sb:#x}, {diff} B differ")
    ok &= check("main BSS zero", bytes(r.mu.mem_read(m + fsz, msz - fsz)) == bytes(msz - fsz))
    ok &= check("far block zero", bytes(r.mu.mem_read(fb, far)) == bytes(far))
    ok &= check("scratch block zero", bytes(r.mu.mem_read(sb, scr)) == bytes(scr))
    ok &= check("NOVA entry called once with r0 = 0x3f100", r.entry_calls == [0x3f100], str([hex(x) for x in r.entry_calls]))
    ok &= check("blocks 64-aligned, kept (nothing released)", m % 64 == 0 and fb % 64 == 0 and sb % 64 == 0 and not r.released)
    ok &= check("stock sites untouched", all(bytes(r.mu.mem_read(a, 4)) == o for a, o in SITES))
    ok &= check("G7BOOT.LOG written before NOVA starts", r.log.startswith(b"G7BOOT step=00000007 why=00000000 main=%08x" % m),
                r.log.decode(errors="replace").strip())

    print("2 warm restart (patched sites + veneers left by a previous NOVA)")
    r = Run(outdir, nova, warm=True); st = r.run()
    ok &= check("our 5 sites restored", all(bytes(r.mu.mem_read(a, 4)) == o for a, o in SITES[:5]) and st["restored"] == 5,
                f"restored {st['restored']}")
    ok &= check("foreign branch left alone", bytes(r.mu.mem_read(r.foreign, 4)) == enc_bl(r.foreign, 0x100000))
    ok &= check("veneers cleared", bytes(r.mu.mem_read(VENEER, 0x100)) == bytes(0x100))
    ok &= check("still loads", st["step"] == 7, f"step {st['step']:#x}")

    print("3 corrupted NOVAG7.BIN")
    bad = bytearray(nova); bad[hs + 0x1000] ^= 0x01
    r = Run(outdir, bytes(bad)); st = r.run()
    ok &= check("refused by checksum (why 8)", st["step"] & 0x80 and st["why"] == 8, f"step {st['step']:#x} why {st['why']}")
    ok &= check("log says why 8", b"why=00000008" in r.log)
    ok &= check("NOVA entry not called", not r.entry_calls)
    ok &= check("all 3 blocks released", sorted(p for p, _ in r.released) == [3, 4, 11], str(r.released))

    print("4 pool 11 without the free margin")
    fr = dict(FREE); fr[11] = scr + 64 + 0x1000                    # less than scratch + 16 KiB margin
    r = Run(outdir, nova, free=fr); st = r.run()
    ok &= check("refused at allocation (why 4)", st["step"] & 0x80 and st["why"] == 4, f"step {st['step']:#x} why {st['why']}")
    ok &= check("pool 11 never allocated, others released", 11 not in r.alloc and sorted(p for p, _ in r.released) == sorted(r.alloc))
    ok &= check("NOVA entry not called", not r.entry_calls)

    print("5 no NOVAG7.BIN on the card")
    r = Run(outdir, None); st = r.run()
    ok &= check("refused (why 1), nothing allocated", st["step"] & 0x80 and st["why"] == 1 and not r.alloc, f"step {st['step']:#x} why {st['why']}")

    print("6 camera never reaches live view")
    r = Run(outdir, nova, live=False); st = r.run()
    ok &= check("refused after the 30 s wait (why 9), nothing allocated", st["step"] & 0x80 and st["why"] == 9 and not r.alloc,
                f"step {st['step']:#x} why {st['why']}, waited {r.ticks - 1000} ms")
    ok &= check("log says why 9", b"why=00000009" in r.log, r.log.decode(errors="replace").strip())

    print("emu_g7boot: " + ("ALL PASS" if ok else "FAILURES"))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
