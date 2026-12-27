// DecompileFuncs.java -- decompile a set of addresses (and list functions in the fs-module range)
// to verify the fs_* mapping and identify fs_write / fs_seek. @category NOVA.G7
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;

public class DecompileFuncs extends GhidraScript {
    public void run() throws Exception {
        DecompInterface dec = new DecompInterface();
        dec.openProgram(currentProgram);
        // 1) list every function whose entry is in the fs-module window, with signature
        Address lo = toAddr(0x2b0000L), hi = toAddr(0x2b2000L);
        println("==== functions in 0x2b0000..0x2b2000 ====");
        FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true);
        while (it.hasNext()) {
            Function f = it.next();
            Address e = f.getEntryPoint();
            if (e.compareTo(lo) >= 0 && e.compareTo(hi) < 0) {
                println(String.format("  %s  %s  (called by %d)",
                        e, f.getSignature().getPrototypeString(), f.getSymbol().getReferenceCount()));
            }
        }
        // 2) decompile the asked addresses
        String[] args = getScriptArgs();
        for (String a : args) {
            Address addr = toAddr(Long.decode(a).longValue());
            Function f = currentProgram.getFunctionManager().getFunctionContaining(addr);
            if (f == null) {   // Ghidra missed it: disassemble (Thumb) + create a function so we can decompile
                try { disassemble(addr); } catch (Exception e) {}
                try { f = createFunction(addr, null); } catch (Exception e) {}
            }
            println("\n==== decompile " + a + " (" + (f != null ? f.getName() : "?") + ") ====");
            if (f == null) { println("  no function"); continue; }
            DecompileResults r = dec.decompileFunction(f, 60, monitor);
            if (r != null && r.decompileCompleted()) {
                String c = r.getDecompiledFunction().getC();
                if (c.length() > 1600) c = c.substring(0, 1600) + "\n... (truncated)";
                println(c);
            } else println("  decompile failed");
        }
        dec.dispose();
    }
}
