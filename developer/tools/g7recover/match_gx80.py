#!/usr/bin/env python3
"""Locate G7 twins of known GX80 functions by normalized-instruction fingerprint matching.

The GX80 and the G7 are close-generation Panasonic bodies that share the same uITRON kernel and much
of the same code, so a GX80 function (whose address we know from sdk/gx80.h) usually has a near-identical
body in the G7 modulo relocation. This matches them: it fingerprints a GX80 function as a sequence of
*normalized* Thumb instructions (mnemonics + operand shape, with immediates and branch/pc-relative
targets masked out so relocation doesn't matter), then finds the G7 function-entry whose fingerprint
best matches.

Use it to resolve the remaining platform symbols (acre_tsk gx80 0x2cc70, indicator_set gx80 0x243c2e)
and to cross-check the ones already found (fs, kernel, caches).

    python3 match_gx80.py --gx80 ../../../decrypted_v12/program.plaintext.bin \
                          --g7   ../../../decrypted_g7/program.plaintext.bin
Needs capstone (pip install capstone). Both images are linked at 0x20000.
"""
from __future__ import annotations
import argparse, struct, sys
from pathlib import Path

import capstone

BASE = 0x20000

# known GX80 v1.2 symbols (from developer/sdk/gx80.h) -> we want each one's G7 twin.
# GX80 addresses are firmware v1.3 here (translated from the sdk/gx80.h v1.2 values via
# developer/tools/port13/addrmap_v12_v13.tsv), so pass --gx80 the decrypted v1.3 program.
KNOWN_GX80 = {
    "acre_tsk":      (0x2cc70, True),
    "indicator_set": (0x243cae, True),
    "fs_open":       (0x317850, True),
    "fs_read":       (0x31795c, True),
    "fs_write":      (0x31799a, True),
    "fs_close":      (0x31794e, True),
    "fs_seek":       (0x3179d6, True),
    "os_sleep_ms":   (0x2e53c,  True),   # == dly_tsk
    "sys_ticks":     (0x325e8,  True),
    "get_pri":       (0x2e680,  True),
    "chg_pri":       (0x2ce18,  True),
}
# The G7 twins we resolved, so the matcher's output is self-checking: every row must say MATCH.
G7_KNOWN = {
    "acre_tsk": 0x2c978, "indicator_set": 0x23ca96,
    "fs_open": 0x2bf1cc, "fs_read": 0x2bf2d8, "fs_write": 0x2bf316, "fs_close": 0x2bf2ca,
    "fs_seek": 0x2bf352, "os_sleep_ms": 0x2e244, "sys_ticks": 0x32348,
    "get_pri": 0x2e388, "chg_pri": 0x2cb20,
}

md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)


def norm_fingerprint(code: bytes, addr: int, n: int = 40):
    """Normalized instruction tokens: mnemonic + operand shape with imms/targets masked."""
    toks = []
    for ins in md.disasm(code, addr):
        op = ins.op_str
        # mask hex immediates and absolute targets; keep register names and structure
        s = []
        for part in op.replace(",", " , ").split():
            if part.startswith("#") or part.startswith("0x") or part.startswith("#0x"):
                s.append("K")
            elif part.startswith("r") or part in ("sp", "lr", "pc", "{", "}", ",", "!", "[", "]"):
                s.append(part)
            else:
                s.append(part)
        toks.append(ins.mnemonic + ":" + " ".join(s))
        if len(toks) >= n:
            break
    return toks


def func_entries(prog: bytes, lo=0, hi=None):
    """Candidate function entries: Thumb push{...,lr} (B5xx) / push.w {...} (E92D) prologues."""
    hi = hi if hi is not None else len(prog)
    ents = []
    o = lo
    while o < hi - 2:
        hw = prog[o] | (prog[o + 1] << 8)
        if ((hw & 0xFE00) == 0xB400 and (hw & 0x0100)) or hw == 0xE92D:
            ents.append(o + BASE)
        o += 2
    return ents


def score(a, b):
    """Fraction of matching tokens in order (prefix LCS-ish)."""
    m = 0
    for x, y in zip(a, b):
        if x == y:
            m += 1
        else:
            break
    inorder = m
    setscore = len(set(a) & set(b)) / max(1, len(set(a)))
    return inorder + setscore  # weight exact prefix, then token overlap


def best_match(gx80: bytes, g7: bytes, gx_addr: int, g7_entries):
    fp = norm_fingerprint(gx80[gx_addr - BASE: gx_addr - BASE + 0x200], gx_addr)
    best = (None, -1.0)
    for e in g7_entries:
        off = e - BASE
        cand = norm_fingerprint(g7[off: off + 0x200], e, len(fp))
        sc = score(fp, cand)
        if sc > best[1]:
            best = (e, sc)
    return best, len(fp)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--gx80", required=True)
    ap.add_argument("--g7", required=True)
    ap.add_argument("--window", type=lambda s: int(s, 0), default=0,
                    help="restrict G7 search to +/- this many bytes around the GX80 address (0 = whole image)")
    a = ap.parse_args()
    gx80 = Path(a.gx80).read_bytes()
    g7 = Path(a.g7).read_bytes()
    print("GX80:", len(gx80), "bytes   G7:", len(g7), "bytes   base", hex(BASE))

    allents = func_entries(g7)
    print("G7 candidate function entries:", len(allents), "\n")
    print(f"{'symbol':14s} {'gx80':>9s} -> {'g7 match':>9s}  score  fp  {'expected':>9s} {'ok'}")
    for name, (addr, _) in KNOWN_GX80.items():
        ents = allents
        if a.window:
            ents = [e for e in allents if abs((e - BASE) - (addr - BASE)) <= a.window]
        (m, sc), fplen = best_match(gx80, g7, addr, ents)
        exp = G7_KNOWN.get(name)
        ok = "" if exp is None else ("MATCH" if m == exp else f"!= {exp:#x}")
        print(f"{name:14s} {addr:#09x} -> {m:#09x}  {sc:5.2f}  {fplen:2d}  "
              f"{(exp and hex(exp)) or '-':>9s} {ok}")
    print("\nHigh score + correct cross-checks => trust the acre_tsk / indicator_set rows.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
