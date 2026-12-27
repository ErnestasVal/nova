// EnableAggressive.java -- PRE-script: turn on aggressive instruction finders so Ghidra recovers
// functions reached only via indirect dispatch (the task-management module). @category NOVA.G7
import ghidra.app.script.GhidraScript;
import ghidra.framework.options.Options;

public class EnableAggressive extends GhidraScript {
    public void run() throws Exception {
        Options opt = currentProgram.getOptions("Analyzers");
        // log the exact option names so we can confirm what exists
        println("[pre] analyzer options:");
        for (String n : opt.getOptionNames()) {
            if (n.toLowerCase().contains("aggressive") || n.toLowerCase().contains("instruction")
                || n.toLowerCase().contains("arm") || n.toLowerCase().contains("reference")) {
                println("   " + n + " = " + opt.getValueAsString(n));
            }
        }
        // enable the aggressive finders (names as they appear in the Analyzers options)
        String[] on = {
            "ARM Aggressive Instruction Finder",
            "ARM Aggressive Instruction Finder.Create Analysis Bookmarks",
            "Aggressive Instruction Finder",
            "Decompiler Parameter ID",
        };
        for (String name : on) {
            try { setAnalysisOption(currentProgram, name, "true"); println("[pre] set " + name + "=true"); }
            catch (Exception e) { println("[pre] (skip " + name + ": " + e.getMessage() + ")"); }
        }
    }
}
