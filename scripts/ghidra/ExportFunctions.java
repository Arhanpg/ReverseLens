// ReverseLens: bounded, headless function/decompiler export for authorized local binaries.
// This exports machine-code-derived pseudocode, not original proprietary source.
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileWriter;
import java.nio.charset.StandardCharsets;

import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;

public class ExportFunctions extends GhidraScript {

    private String jsonEscape(String value) {
        if (value == null) return "";
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            switch (c) {
                case '\\': out.append("\\\\"); break;
                case '"': out.append("\\\""); break;
                case '\n': out.append("\\n"); break;
                case '\r': out.append("\\r"); break;
                case '\t': out.append("\\t"); break;
                default:
                    if (c < 0x20) out.append(String.format("\\u%04x", (int)c));
                    else out.append(c);
            }
        }
        return out.toString();
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) {
            printerr("Usage: ExportFunctions.java <output-json> [max-functions]");
            return;
        }
        File output = new File(args[0]);
        int maxFunctions = 300;
        if (args.length > 1) {
            try { maxFunctions = Math.max(1, Math.min(2000, Integer.parseInt(args[1]))); }
            catch (NumberFormatException ignored) { }
        }
        File parent = output.getAbsoluteFile().getParentFile();
        if (parent != null) parent.mkdirs();

        DecompInterface decompiler = new DecompInterface();
        decompiler.setSimplificationStyle("decompile");
        decompiler.openProgram(currentProgram);

        int exported = 0;
        int total = 0;
        try (BufferedWriter writer = new BufferedWriter(
                new FileWriter(output, StandardCharsets.UTF_8))) {
            writer.write("{\n");
            writer.write("\"program\":\"" + jsonEscape(currentProgram.getName()) + "\",\n");
            writer.write("\"language\":\"" + jsonEscape(currentProgram.getLanguageID().toString()) + "\",\n");
            writer.write("\"compiler\":\"" + jsonEscape(currentProgram.getCompilerSpec().getCompilerSpecID().toString()) + "\",\n");
            writer.write("\"functions\":[\n");

            FunctionIterator iterator = currentProgram.getFunctionManager().getFunctions(true);
            boolean first = true;
            while (iterator.hasNext() && exported < maxFunctions && !monitor.isCancelled()) {
                Function function = iterator.next();
                total++;
                if (function.isExternal()) continue;

                String pseudocode = "";
                String error = "";
                try {
                    DecompileResults result = decompiler.decompileFunction(function, 30, monitor);
                    if (result != null && result.decompileCompleted()
                            && result.getDecompiledFunction() != null) {
                        pseudocode = result.getDecompiledFunction().getC();
                    } else if (result != null) {
                        error = result.getErrorMessage();
                    }
                } catch (Exception e) {
                    error = e.getClass().getSimpleName() + ": " + e.getMessage();
                }

                if (!first) writer.write(",\n");
                first = false;
                writer.write("{\"name\":\"" + jsonEscape(function.getName()) + "\",");
                writer.write("\"entry\":\"" + jsonEscape(function.getEntryPoint().toString()) + "\",");
                writer.write("\"namespace\":\"" + jsonEscape(function.getParentNamespace().getName(true)) + "\",");
                writer.write("\"body_bytes\":" + function.getBody().getNumAddresses() + ",");
                writer.write("\"decompile_error\":\"" + jsonEscape(error) + "\",");
                // Cap individual pseudocode records. This keeps large binaries bounded.
                String capped = pseudocode.length() > 40000 ? pseudocode.substring(0, 40000) : pseudocode;
                writer.write("\"pseudocode_truncated\":" + (pseudocode.length() > capped.length()) + ",");
                writer.write("\"pseudocode\":\"" + jsonEscape(capped) + "\"}");
                exported++;
                monitor.setMessage("ReverseLens: exported " + exported + " functions");
            }
            writer.write("\n],\n");
            writer.write("\"function_count_scanned\":" + total + ",\n");
            writer.write("\"function_count_exported\":" + exported + ",\n");
            writer.write("\"max_functions\":" + maxFunctions + "\n");
            writer.write("}\n");
        } finally {
            decompiler.dispose();
        }
    }
}
