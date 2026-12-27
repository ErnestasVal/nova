# find_platform_syms.py -- Ghidra headless post-analysis script for the Lumix DMC-G7 program.
#
# Purpose: after Ghidra auto-analysis has recovered functions and (crucially) resolved the
# cross-references that hand-rolled byte scanners miss, locate the Tier-1 platform symbols for
# a NOVA port -- above all fs_open and its sibling file-API cluster -- and emit sdk/g7.h.
#
# Run via ../run_ghidra.sh (which calls analyzeHeadless with image base 0x20000, ARM:LE:32:v7).
# Jython (Python 2.7) compatible: no f-strings, print via __future__.
#
# @category NOVA.G7
from __future__ import print_function
import os

from ghidra.program.model.symbol import RefType, SourceType
from ghidra.program.model.data import Pointer

BASE = 0x20000
OUT_DIR = None   # set from script args below

fm = currentProgram.getFunctionManager()
st = currentProgram.getSymbolTable()
rm = currentProgram.getReferenceManager()
listing = currentProgram.getListing()
af = currentProgram.getAddressFactory().getDefaultAddressSpace()

def A(x):
    return af.getAddress(x)

def func_at(addr):
    return fm.getFunctionContaining(addr)

# ---------------------------------------------------------------- known anchors (already confirmed)
# Cache + IRQ routines, re-derived by CP15-encoding scan and disassembly (see g7_symbols.tsv).
KNOWN = [
    ("dcache_clean",            0x40d714, "arm"),
    ("icache_invalidate_all",   0x40d828, "arm"),
    ("dcache_clean_invalidate", 0x40d600, "arm"),
    ("irq_disable",             0x40d5e0, "arm"),
    ("irq_enable",              0x40d5f0, "arm"),
]

def label_known():
    out = []
    for name, addr, mode in KNOWN:
        a = A(addr)
        f = fm.getFunctionAt(a)
        if f is None:
            # force a function there so it's labelled even if analysis set it as ARM data
            try:
                f = createFunction(a, name)
            except Exception:
                f = None
        if f is not None and f.getName().startswith("FUN_"):
            try:
                f.setName(name, SourceType.USER_DEFINED)
            except Exception:
                pass
        out.append((name, addr, f is not None))
    return out

# ---------------------------------------------------------------- string-anchored fs_open hunt
def is_pathish(s):
    if s is None:
        return False
    s = s.strip()
    if len(s) < 4:
        return False
    low = s.lower()
    if ":\\" in s:
        return True
    for ext in (".upd", ".dyc", ".txt", ".bin", ".jpg", ".dat", ".cfg"):
        if low.endswith(ext):
            return True
    return False

def defined_path_strings():
    """Return [(address, text)] for defined strings that look like file paths."""
    res = []
    di = listing.getDefinedData(True)
    while di.hasNext():
        d = di.next()
        try:
            val = d.getValue()
        except Exception:
            val = None
        if val is None:
            continue
        s = None
        try:
            # StringDataInstance / java String
            s = val if isinstance(val, str) else (val.toString() if hasattr(val, "toString") else None)
        except Exception:
            s = None
        if s and is_pathish(s):
            res.append((d.getAddress(), s))
    return res

def code_refs_to(addr):
    """Code addresses that reference `addr`, following one level of data-pointer indirection."""
    out = []
    for r in rm.getReferencesTo(addr):
        fa = r.getFromAddress()
        f = func_at(fa)
        if f is not None:
            out.append(fa)
        else:
            # `addr` is referenced from DATA (a pointer in .data/.rodata). Follow refs to that pointer.
            for r2 in rm.getReferencesTo(fa):
                fa2 = r2.getFromAddress()
                if func_at(fa2) is not None:
                    out.append(fa2)
    return out

def calls_after(site_addr, limit_bytes=0x120):
    """Call targets (functions) invoked at/after site_addr, within its function, up to limit_bytes."""
    f = func_at(site_addr)
    if f is None:
        return []
    end = f.getBody().getMaxAddress()
    out = []
    ins = listing.getInstructionAt(site_addr)
    scanned = 0
    while ins is not None and ins.getAddress().compareTo(end) <= 0 and scanned < limit_bytes:
        ft = ins.getFlowType()
        if ft is not None and ft.isCall():
            for ref in ins.getReferencesFrom():
                tf = fm.getFunctionAt(ref.getToAddress())
                if tf is not None:
                    out.append(tf.getEntryPoint().getOffset())
        ins = ins.getNext()
        scanned += 2
    return out

def find_fs_cluster():
    strings = defined_path_strings()
    print("[fs] path-like strings:", len(strings))
    callee_votes = {}        # callee_addr -> set(path_func_addr)
    for saddr, text in strings:
        for site in code_refs_to(saddr):
            pf = func_at(site)
            pfa = pf.getEntryPoint().getOffset() if pf else None
            for c in calls_after(site):
                callee_votes.setdefault(c, set()).add(pfa)
    # callees called from >=2 distinct path-handling functions
    cands = sorted([a for a, v in callee_votes.items() if len(v) >= 2])
    print("[fs] candidate callees (>=2 path funcs):", [hex(a) for a in cands])
    # tightest cluster of 3-6 candidates within 0x240 bytes = the file-API module
    best = None
    for i in range(len(cands)):
        grp = [cands[i]]
        for j in range(i + 1, len(cands)):
            if cands[j] - cands[i] <= 0x240:
                grp.append(cands[j])
        if len(grp) >= 3 and (best is None or len(grp) > len(best)):
            best = grp
    return best, callee_votes

# GX80 file-API order by ascending address: open, close, read, write, seek.
FS_ORDER = ["fs_open", "fs_close", "fs_read", "fs_write", "fs_seek"]

def emit_g7h(known_rows, fs_map, out_path):
    L = []
    L.append("/* g7.h (AUTO-DRAFT from Ghidra) -- Lumix DMC-G7 fw2.2 entry points for a NOVA port.")
    L.append(" * Program image base 0x%05x. CONFIRMED = disassembled/validated; CHECK = Ghidra heuristic," % BASE)
    L.append(" * verify before trusting. Fill the TODOs with a second Ghidra pass. */")
    L.append("#pragma once")
    L.append("typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;")
    L.append("typedef struct { u8 raw[0x20]; } fs_file;")
    L.append("#define FW(ret, name, addr, ...) static ret (* const name)(__VA_ARGS__) = (ret (*)(__VA_ARGS__))((addr) | 1)")
    L.append("")
    L.append("/* ---- caches / IRQ (ARM-mode) -- CONFIRMED ---- */")
    L.append("static void (* const dcache_clean)(void *addr, u32 len)  = (void (*)(void *, u32))0x40d714;")
    L.append("static void (* const icache_invalidate_all)(void)        = (void (*)(void))0x40d828;")
    L.append("static inline u32  irq_lock(void){u32 s;__asm__ volatile(\"mrs %0,cpsr\\n\\tcpsid i\":\"=r\"(s)::\"memory\");return s;}")
    L.append("static inline void irq_restore(u32 s){__asm__ volatile(\"msr cpsr_c,%0\"::\"r\"(s):\"memory\");}")
    L.append("")
    L.append("/* ---- filesystem (Thumb) -- CHECK: located via path-string xrefs in Ghidra ---- */")
    for nm in FS_ORDER:
        a = fs_map.get(nm)
        if a is not None:
            L.append("FW(int,  %-8s 0x%06x, fs_file *f /* ...verify args vs gx80 */);" % (nm + ",", a))
        else:
            L.append("/* %-8s TODO (not resolved this pass) */" % nm)
    L.append("")
    L.append("/* ---- kernel (Thumb) -- TODO: os_sleep_ms 0x2e53c, acre_tsk 0x2cc70, sys_ticks 0x325e8,")
    L.append(" *      get_pri 0x2e680, chg_pri 0x2ce18, indicator_set 0x243c2e  (gx80 addrs, re-derive) */")
    fh = open(out_path, "w")
    fh.write("\n".join(L) + "\n")
    fh.close()

def main():
    import sys
    args = getScriptArgs()
    out_dir = args[0] if args and len(args) > 0 else os.getcwd()
    print("=" * 70)
    print("G7 platform-symbol finder -- output dir:", out_dir)
    print("=" * 70)

    known = label_known()
    print("\n[known anchors] labelled:")
    for name, addr, ok in known:
        print("   %-24s 0x%06x  %s" % (name, addr, "ok" if ok else "NOT FOUND (analysis gap)"))

    cluster, votes = find_fs_cluster()
    fs_map = {}
    print("\n[fs] cluster:", [hex(a) for a in cluster] if cluster else None)
    if cluster:
        cluster = sorted(cluster)
        for i, a in enumerate(cluster[:len(FS_ORDER)]):
            fs_map[FS_ORDER[i]] = a
            f = fm.getFunctionAt(A(a))
            if f is not None and f.getName().startswith("FUN_"):
                try:
                    f.setName(FS_ORDER[i], SourceType.USER_DEFINED)
                except Exception:
                    pass
        for nm in FS_ORDER:
            if nm in fs_map:
                print("   %-8s = 0x%06x  (RAM 0x%06x)  calls=%d" %
                      (nm, fs_map[nm], fs_map[nm], len(votes.get(fs_map[nm], []))))

    g7h = os.path.join(out_dir, "g7.h")
    emit_g7h(known, fs_map, g7h)
    print("\n[emit] wrote", g7h)
    rep = os.path.join(out_dir, "findings.txt")
    fh = open(rep, "w")
    fh.write("G7 platform-symbol findings\n")
    for name, addr, ok in known:
        fh.write("known %-24s 0x%06x %s\n" % (name, addr, "ok" if ok else "MISSING"))
    for nm in FS_ORDER:
        fh.write("fs    %-8s %s\n" % (nm, ("0x%06x" % fs_map[nm]) if nm in fs_map else "TODO"))
    fh.close()
    print("[emit] wrote", rep)

main()
