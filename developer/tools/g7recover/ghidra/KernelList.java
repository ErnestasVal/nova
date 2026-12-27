// KernelList.java -- list functions in the kernel service region with call counts + whether they
// contain the uITRON error constant 0xffffffee (E_ID) / 0xffffffef (E_PAR), a kernel-service marker.
// Range from args: lo hi (hex). @category NOVA.G7
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.InstructionIterator;

public class KernelList extends GhidraScript {
    public void run() throws Exception {
        String[] a = getScriptArgs();
        long lo = a.length > 0 ? Long.decode(a[0]) : 0x28000L;
        long hi = a.length > 1 ? Long.decode(a[1]) : 0x33000L;
        Address A = toAddr(lo), B = toAddr(hi);
        println(String.format("==== kernel functions 0x%x..0x%x ====", lo, hi));
        FunctionIterator it = currentProgram.getFunctionManager().getFunctions(A, true);
        while (it.hasNext()) {
            Function f = it.next();
            if (f.getEntryPoint().compareTo(B) >= 0) break;
            // scan body for E_ID/E_PAR immediate markers
            boolean kern = false;
            InstructionIterator ii = currentProgram.getListing().getInstructions(f.getBody(), true);
            int n = 0;
            while (ii.hasNext() && n < 400) {
                Instruction ins = ii.next(); n++;
                String s = ins.toString();
                if (s.contains("0xffffffee") || s.contains("0xffffffef") || s.contains("-0x12") || s.contains("-0x11")) { kern = true; break; }
            }
            println(String.format("  %s  calls=%-4d  %s%s", f.getEntryPoint(),
                    f.getSymbol().getReferenceCount(), kern ? "[uITRON] " : "         ",
                    f.getSignature().getPrototypeString()));
        }
    }
}
