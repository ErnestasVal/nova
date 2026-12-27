// FindPlatformSyms.java -- Ghidra headless post-analysis script (Java; no PyGhidra/Jython needed).
//
// After auto-analysis recovers functions and resolves cross-references, locate the Tier-1 platform
// symbols for a NOVA port on the Lumix DMC-G7 -- above all fs_open and its file-API sibling cluster
// -- and emit sdk/g7.h. Run via run_ghidra.sh (image base 0x20000, ARM:LE:32:v7).
//
// @category NOVA.G7
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.address.AddressSpace;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.DataIterator;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.Listing;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceManager;
import ghidra.program.model.symbol.SourceType;

import java.io.File;
import java.io.FileWriter;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;

public class FindPlatformSyms extends GhidraScript {

    static final long BASE = 0x20000L;
    FunctionManager fm;
    ReferenceManager rm;
    Listing listing;
    AddressSpace space;

    Address A(long off) { return space.getAddress(off); }

    // Confirmed cache/IRQ routines (CP15-encoding scan + disassembly); re-labelled as a sanity anchor.
    static final Object[][] KNOWN = {
        {"dcache_clean",            0x40d714L},
        {"icache_invalidate_all",   0x40d828L},
        {"dcache_clean_invalidate", 0x40d600L},
        {"irq_disable",             0x40d5e0L},
        {"irq_enable",              0x40d5f0L},
    };
    static final String[] FS_ORDER = {"fs_open", "fs_close", "fs_read", "fs_write", "fs_seek"};

    boolean pathish(String s) {
        if (s == null) return false;
        s = s.trim();
        if (s.length() < 4) return false;
        if (s.contains(":\\")) return true;
        String low = s.toLowerCase();
        String[] ext = {".upd", ".dyc", ".txt", ".bin", ".jpg", ".dat", ".cfg"};
        for (String e : ext) if (low.endsWith(e)) return true;
        return false;
    }

    List<long[]> labelKnown() {
        List<long[]> out = new ArrayList<long[]>();
        for (Object[] k : KNOWN) {
            String name = (String) k[0];
            long addr = (Long) k[1];
            Address a = A(addr);
            Function f = fm.getFunctionAt(a);
            if (f == null) {
                try { f = createFunction(a, name); } catch (Exception e) { f = null; }
            }
            if (f != null && f.getName().startsWith("FUN_")) {
                try { f.setName(name, SourceType.USER_DEFINED); } catch (Exception e) {}
            }
            out.add(new long[]{addr, f != null ? 1 : 0});
        }
        return out;
    }

    List<Address> definedPathStrings() {
        List<Address> res = new ArrayList<Address>();
        DataIterator di = listing.getDefinedData(true);
        while (di.hasNext()) {
            Data d = di.next();
            Object v = null;
            try { v = d.getValue(); } catch (Exception e) {}
            if (v instanceof String && pathish((String) v)) res.add(d.getAddress());
        }
        return res;
    }

    // Code addresses referencing `addr`, following one level of data-pointer indirection.
    List<Address> codeRefsTo(Address addr) {
        List<Address> out = new ArrayList<Address>();
        for (Reference r : rm.getReferencesTo(addr)) {
            Address fa = r.getFromAddress();
            if (fm.getFunctionContaining(fa) != null) {
                out.add(fa);
            } else {
                for (Reference r2 : rm.getReferencesTo(fa)) {
                    Address fa2 = r2.getFromAddress();
                    if (fm.getFunctionContaining(fa2) != null) out.add(fa2);
                }
            }
        }
        return out;
    }

    // Function entry offsets called at/after siteAddr within its function, up to limitBytes.
    List<Long> callsAfter(Address siteAddr, int limitBytes) {
        List<Long> out = new ArrayList<Long>();
        Function f = fm.getFunctionContaining(siteAddr);
        if (f == null) return out;
        Address end = f.getBody().getMaxAddress();
        Instruction ins = listing.getInstructionAt(siteAddr);
        int scanned = 0;
        while (ins != null && ins.getAddress().compareTo(end) <= 0 && scanned < limitBytes) {
            if (ins.getFlowType() != null && ins.getFlowType().isCall()) {
                for (Reference ref : ins.getReferencesFrom()) {
                    Function tf = fm.getFunctionAt(ref.getToAddress());
                    if (tf != null) out.add(tf.getEntryPoint().getOffset());
                }
            }
            scanned += ins.getLength();
            ins = ins.getNext();
        }
        return out;
    }

    public void run() throws Exception {
        fm = currentProgram.getFunctionManager();
        rm = currentProgram.getReferenceManager();
        listing = currentProgram.getListing();
        space = currentProgram.getAddressFactory().getDefaultAddressSpace();

        String[] args = getScriptArgs();
        String outDir = (args != null && args.length > 0) ? args[0] : ".";
        new File(outDir).mkdirs();

        println("G7 platform-symbol finder -- out: " + outDir);

        List<long[]> known = labelKnown();
        println("[known] anchors:");
        for (int i = 0; i < KNOWN.length; i++) {
            long[] k = known.get(i);
            println(String.format("   %-24s 0x%06x  %s", KNOWN[i][0], k[0], k[1] == 1 ? "ok" : "MISSING"));
        }

        // votes: callee entry -> set of path-handling function entries
        Map<Long, Set<Long>> votes = new HashMap<Long, Set<Long>>();
        List<Address> strings = definedPathStrings();
        println("[fs] path-like strings: " + strings.size());
        for (Address s : strings) {
            for (Address site : codeRefsTo(s)) {
                Function pf = fm.getFunctionContaining(site);
                Long pfa = pf != null ? pf.getEntryPoint().getOffset() : -1L;
                for (Long c : callsAfter(site, 0x120)) {
                    Set<Long> set = votes.get(c);
                    if (set == null) { set = new HashSet<Long>(); votes.put(c, set); }
                    set.add(pfa);
                }
            }
        }
        // candidates called from >= 2 distinct path functions
        List<Long> cands = new ArrayList<Long>();
        for (Map.Entry<Long, Set<Long>> e : votes.entrySet()) if (e.getValue().size() >= 2) cands.add(e.getKey());
        Collections.sort(cands);
        StringBuilder cs = new StringBuilder();
        for (Long c : cands) cs.append(String.format("0x%06x ", c));
        println("[fs] candidate callees (>=2 path funcs): " + cs);

        // tightest cluster of >=3 candidates within 0x240 bytes = the file-API module
        List<Long> best = null;
        for (int i = 0; i < cands.size(); i++) {
            List<Long> grp = new ArrayList<Long>();
            grp.add(cands.get(i));
            for (int j = i + 1; j < cands.size(); j++)
                if (cands.get(j) - cands.get(i) <= 0x240) grp.add(cands.get(j));
            if (grp.size() >= 3 && (best == null || grp.size() > best.size())) best = grp;
        }

        Map<String, Long> fsMap = new TreeMap<String, Long>();
        if (best != null) {
            Collections.sort(best);
            println("[fs] cluster: " + best);
            for (int i = 0; i < best.size() && i < FS_ORDER.length; i++) {
                long a = best.get(i);
                fsMap.put(FS_ORDER[i], a);
                Function f = fm.getFunctionAt(A(a));
                if (f != null && f.getName().startsWith("FUN_")) {
                    try { f.setName(FS_ORDER[i], SourceType.USER_DEFINED); } catch (Exception e) {}
                }
                println(String.format("   %-8s = 0x%06x  calls from %d path funcs",
                        FS_ORDER[i], a, votes.get(a).size()));
            }
        } else {
            println("[fs] no cluster found (see candidates above)");
        }

        emitG7h(outDir, fsMap);
        emitFindings(outDir, known, fsMap);
        println("[emit] wrote " + outDir + "/g7.h and findings.txt");
    }

    void emitG7h(String outDir, Map<String, Long> fsMap) throws Exception {
        StringBuilder b = new StringBuilder();
        b.append("/* g7.h (AUTO-DRAFT from Ghidra) -- Lumix DMC-G7 fw2.2, program image base 0x20000.\n");
        b.append(" * CONFIRMED = disassembled/validated; CHECK = Ghidra heuristic, verify in decompiler. */\n");
        b.append("#pragma once\n");
        b.append("typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;\n");
        b.append("typedef struct { u8 raw[0x20]; } fs_file;\n");
        b.append("#define FW(ret, name, addr, ...) static ret (* const name)(__VA_ARGS__) = (ret (*)(__VA_ARGS__))((addr) | 1)\n\n");
        b.append("/* ---- caches / IRQ (ARM-mode) -- CONFIRMED ---- */\n");
        b.append("static void (* const dcache_clean)(void *addr, u32 len) = (void (*)(void *, u32))0x40d714;\n");
        b.append("static void (* const icache_invalidate_all)(void)       = (void (*)(void))0x40d828;\n");
        b.append("static inline u32  irq_lock(void){u32 s;__asm__ volatile(\"mrs %0,cpsr\\n\\tcpsid i\":\"=r\"(s)::\"memory\");return s;}\n");
        b.append("static inline void irq_restore(u32 s){__asm__ volatile(\"msr cpsr_c,%0\"::\"r\"(s):\"memory\");}\n\n");
        b.append("/* ---- filesystem (Thumb) -- CHECK: located via path-string xrefs ---- */\n");
        for (String nm : FS_ORDER) {
            Long a = fsMap.get(nm);
            if (a != null) b.append(String.format("FW(int,  %-9s 0x%06x, fs_file *f /* verify args vs gx80 */);\n", nm + ",", a));
            else b.append(String.format("/* %-8s TODO (not resolved this pass) */\n", nm));
        }
        b.append("\n/* ---- kernel (Thumb) -- TODO: os_sleep_ms, acre_tsk, sys_ticks, get_pri, chg_pri, indicator_set */\n");
        FileWriter w = new FileWriter(new File(outDir, "g7.h"));
        w.write(b.toString());
        w.close();
    }

    void emitFindings(String outDir, List<long[]> known, Map<String, Long> fsMap) throws Exception {
        StringBuilder b = new StringBuilder("G7 platform-symbol findings\n");
        for (int i = 0; i < KNOWN.length; i++)
            b.append(String.format("known %-24s 0x%06x %s\n", KNOWN[i][0], known.get(i)[0], known.get(i)[1] == 1 ? "ok" : "MISSING"));
        for (String nm : FS_ORDER)
            b.append(String.format("fs    %-8s %s\n", nm, fsMap.containsKey(nm) ? String.format("0x%06x", fsMap.get(nm)) : "TODO"));
        FileWriter w = new FileWriter(new File(outDir, "findings.txt"));
        w.write(b.toString());
        w.close();
    }
}
