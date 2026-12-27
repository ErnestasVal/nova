"""Scan the G7 program for Thumb BL instructions, reconstruct targets, tally call-counts.
Hot targets = shared primitives (fs_open, memcpy, malloc, sprintf, kernel calls, ...)."""
import sys, os, struct, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import g7dis
BASE = 0x20000

def bl_targets(prog=None):
    if prog is None: prog = g7dis.prog()
    tally = collections.Counter()
    sites = collections.defaultdict(list)
    n = len(prog)
    for off in range(0, n-4, 2):
        hw1 = prog[off] | (prog[off+1] << 8)
        if (hw1 & 0xF800) != 0xF000:         # BL/BLX first halfword: 11110
            continue
        hw2 = prog[off+2] | (prog[off+3] << 8)
        if (hw2 & 0xD000) != 0xD000:          # BL (T1): bits 15,14,12 set, bit12=1
            continue
        S = (hw1 >> 10) & 1
        imm10 = hw1 & 0x3FF
        J1 = (hw2 >> 13) & 1; J2 = (hw2 >> 11) & 1; imm11 = hw2 & 0x7FF
        I1 = 1 - (J1 ^ S); I2 = 1 - (J2 ^ S)
        imm = (S << 24) | (I1 << 23) | (I2 << 22) | (imm10 << 12) | (imm11 << 1)
        if S: imm -= (1 << 25)                 # sign-extend 25-bit
        pc = (off + BASE) + 4
        tgt = (pc + imm) & 0xFFFFFFFF
        tally[tgt | 1] += 1                     # normalize to thumb-odd
        if len(sites[tgt | 1]) < 4: sites[tgt | 1].append(off + BASE)
    return tally, sites

if __name__ == "__main__":
    t, s = bl_targets()
    print("distinct BL targets:", len(t))
    print("\ntop 30 most-called (target, calls):")
    for tgt, c in t.most_common(30):
        print(f"  {tgt & ~1:#010x}  x{c}")
