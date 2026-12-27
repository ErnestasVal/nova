// CallersOf.java -- for each address arg, decompile the target (full) and a few of its callers,
// to tell fs_read / fs_write / fs_seek apart by how the buffer/position arg is used. @category NOVA.G7
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import java.util.Iterator;

public class CallersOf extends GhidraScript {
    DecompInterface dec;

    String c(Function f, int max) {
        if (f == null) return "  (no function)";
        DecompileResults r = dec.decompileFunction(f, 60, monitor);
        if (r == null || !r.decompileCompleted()) return "  (decompile failed)";
        String s = r.getDecompiledFunction().getC();
        return s.length() > max ? s.substring(0, max) + "\n...(truncated)" : s;
    }

    public void run() throws Exception {
        dec = new DecompInterface();
        dec.openProgram(currentProgram);
        for (String a : getScriptArgs()) {
            Address addr = toAddr(Long.decode(a).longValue());
            Function f = currentProgram.getFunctionManager().getFunctionContaining(addr);
            println("\n################ TARGET " + a + " (" + (f != null ? f.getName() : "?") + ") ################");
            println(c(f, 2600));
            if (f == null) continue;
            int n = 0;
            Iterator<Function> it = f.getCallingFunctions(monitor).iterator();
            while (it.hasNext() && n < 14) {
                Function cf = it.next();
                println("\n----- caller " + cf.getEntryPoint() + " " + cf.getName() + " -----");
                println(c(cf, 1700));
                n++;
            }
        }
        dec.dispose();
    }
}
