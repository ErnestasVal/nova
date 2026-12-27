"""movw/movt xref scanner for the G7 program (Thumb-2). Reconstructs addresses loaded by
movw+movt pairs (which this firmware uses instead of literal pools) and maps address -> code sites."""
import struct, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import g7dis
BASE = 0x20000

def _decode(prog):
    """Yield (off, kind, Rd, imm16) for every movw/movt at a 2-byte boundary."""
    n = len(prog)
    for off in range(0, n-4, 2):
        hw1 = prog[off] | (prog[off+1] << 8)
        if (hw1 & 0xFBF0) not in (0xF240, 0xF2C0):
            continue
        hw2 = prog[off+2] | (prog[off+3] << 8)
        if hw2 & 0x8000:
            continue
        i   = (hw1 >> 10) & 1
        imm4 = hw1 & 0xF
        imm3 = (hw2 >> 12) & 7
        Rd  = (hw2 >> 8) & 0xF
        imm8 = hw2 & 0xFF
        imm16 = (imm4 << 12) | (i << 11) | (imm3 << 8) | imm8
        kind = 'movw' if (hw1 & 0xFBF0) == 0xF240 else 'movt'
        yield off, kind, Rd, imm16

def build(prog=None):
    """Return addr(RAM) -> list of movw-site RAM addresses (where the pair starts)."""
    if prog is None: prog = g7dis.prog()
    movw = {}   # off -> (Rd, imm)
    movt = []   # (off, Rd, imm)
    for off, kind, Rd, imm in _decode(prog):
        if kind == 'movw': movw[off] = (Rd, imm)
        else: movt.append((off, Rd, imm))
    xref = {}
    # pair each movt with the nearest preceding movw (within 16 bytes) that has the same Rd
    movw_offs = movw
    for toff, trd, timm in movt:
        for d in range(2, 18, 2):
            w = movw_offs.get(toff - d)
            if w and w[0] == trd:
                addr = (timm << 16) | w[1]
                xref.setdefault(addr, []).append((toff - d) + BASE)
                break
            # also movw immediately after movt (rare)
        else:
            w = movw_offs.get(toff + 4)
            if w and w[0] == trd:
                addr = (timm << 16) | w[1]
                xref.setdefault(addr, []).append(toff + BASE)
    return xref

if __name__ == "__main__":
    xr = build()
    print("distinct addresses materialized by movw/movt:", len(xr))
    for a in [int(x,0) for x in sys.argv[1:]]:
        print(f"  xrefs to {a:#x}: {[hex(s) for s in xr.get(a, [])]}")
