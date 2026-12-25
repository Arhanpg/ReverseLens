// ReverseLens bounded, prioritized headless native analysis export.
// Output is decompiler pseudocode and static references, not original C/C++ source.
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.address.Address;
import ghidra.program.model.address.AddressIterator;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;

public class ExportProgramAnalysis extends ghidra.app.script.GhidraScript {
    private static final int DEFAULT_MAX_FUNCTIONS = 10000;
    private static final int DEFAULT_MAX_CALL_EDGES = 100000;
    private static final int DEFAULT_DECOMPILE_FUNCTIONS = 2500;
    private static final int DEFAULT_MAX_PSEUDOCODE_CHARS = 20000;
    private static final Pattern HIGH_SIGNAL_NAME = Pattern.compile(
        "(?i).*(^|[^a-z0-9])(ad|ads|adunit|admanager|adloader|adview|adshow|"
        + "adrequest|adnetwork|adrevenue|applovin|reward|impression|monet|model|"
        + "predict|inference|score|difficulty|native|jni|config|experiment|remote|"
        + "http|grpc|tensorflow|onnx|xgboost|lightgbm)([^a-z0-9]|$).*"
    );

    private String escape(String value) {
        if (value == null) return "";
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < value.length(); i++) {
            char ch = value.charAt(i);
            switch (ch) {
                case '"': out.append("\\\""); break;
                case '\\': out.append("\\\\"); break;
                case '\n': out.append("\\n"); break;
                case '\r': out.append("\\r"); break;
                case '\t': out.append("\\t"); break;
                default:
                    if (ch < 0x20) out.append(String.format("\\u%04x", (int) ch));
                    else out.append(ch);
            }
        }
        return out.toString();
    }

    private int parseLimit(String[] args, int index, int fallback, int min, int max) {
        if (args.length <= index) return fallback;
        int value = Integer.parseInt(args[index]);
        if (value < min || value > max) {
            throw new IllegalArgumentException("Ghidra export limit out of range at argument " + index);
        }
        return value;
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) throw new IllegalArgumentException("Expected output directory.");
        File outputDirectory = new File(args[0]);
        outputDirectory.mkdirs();

        int maxFunctions = parseLimit(args, 1, DEFAULT_MAX_FUNCTIONS, 100, 50000);
        int maxCallEdges = parseLimit(args, 2, DEFAULT_MAX_CALL_EDGES, 100, 500000);
        int decompileFunctions = parseLimit(args, 3, DEFAULT_DECOMPILE_FUNCTIONS, 0, 20000);
        int maxPseudocodeChars = parseLimit(args, 4, DEFAULT_MAX_PSEUDOCODE_CHARS, 1000, 100000);

        String safeName = currentProgram.getName().replaceAll("[^A-Za-z0-9._-]", "_");
        File output = new File(outputDirectory, safeName + ".json");

        List<Function> functionList = new ArrayList<>();
        FunctionIterator iterator = currentProgram.getFunctionManager().getFunctions(true);
        boolean functionsTruncated = false;
        while (iterator.hasNext() && !monitor.isCancelled()) {
            if (functionList.size() >= maxFunctions) {
                functionsTruncated = true;
                break;
            }
            functionList.add(iterator.next());
        }

        // Prioritize likely monetization, model, inference and configuration functions
        // for pseudocode export while retaining address-ordered coverage in the index.
        List<Function> decompileOrder = new ArrayList<>(functionList);
        decompileOrder.sort(Comparator
            .comparingInt((Function f) -> HIGH_SIGNAL_NAME.matcher(f.getName()).matches() ? 0 : 1)
            .thenComparing(f -> f.getEntryPoint()));
        Set<String> decompileEntries = new HashSet<>();
        for (int i = 0; i < Math.min(decompileFunctions, decompileOrder.size()); i++) {
            decompileEntries.add(decompileOrder.get(i).getEntryPoint().toString());
        }

        DecompInterface decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);
        StringBuilder functionsJson = new StringBuilder();
        StringBuilder callsJson = new StringBuilder();
        Set<String> seenCalls = new HashSet<>();
        int functionCount = 0, callCount = 0, pseudocodeCount = 0;
        boolean firstFunction = true, firstCall = true;

        for (Function function : functionList) {
            if (monitor.isCancelled()) break;
            if (!firstFunction) functionsJson.append(',');
            firstFunction = false;
            String name = function.getName();
            String entry = function.getEntryPoint().toString();
            String pseudocode = "";
            if (decompileEntries.contains(entry)) {
                DecompileResults result = decompiler.decompileFunction(function, 45, monitor);
                if (result != null && result.decompileCompleted() && result.getDecompiledFunction() != null) {
                    pseudocode = result.getDecompiledFunction().getC();
                    if (pseudocode.length() > maxPseudocodeChars)
                        pseudocode = pseudocode.substring(0, maxPseudocodeChars);
                    pseudocodeCount++;
                }
            }
            boolean highSignal = HIGH_SIGNAL_NAME.matcher(name).matches();
            functionsJson.append("{\"name\":\"").append(escape(name))
                .append("\",\"entry\":\"").append(escape(entry))
                .append("\",\"high_signal_name\":").append(highSignal)
                .append(",\"pseudocode\":\"").append(escape(pseudocode)).append("\"}");

            AddressIterator addresses = function.getBody().getAddresses(true);
            while (addresses.hasNext() && callCount < maxCallEdges && !monitor.isCancelled()) {
                Address from = addresses.next();
                Reference[] references = currentProgram.getReferenceManager().getReferencesFrom(from);
                for (Reference reference : references) {
                    if (!reference.getReferenceType().isCall()) continue;
                    Function target = currentProgram.getFunctionManager().getFunctionContaining(reference.getToAddress());
                    if (target == null) continue;
                    String key = entry + "->" + target.getEntryPoint();
                    if (!seenCalls.add(key)) continue;
                    if (!firstCall) callsJson.append(',');
                    firstCall = false;
                    callsJson.append("{\"caller\":\"").append(escape(entry))
                        .append("\",\"callee\":\"").append(escape(target.getEntryPoint().toString()))
                        .append("\",\"caller_name\":\"").append(escape(name))
                        .append("\",\"callee_name\":\"").append(escape(target.getName()))
                        .append("\",\"at\":\"").append(escape(from.toString())).append("\"}");
                    callCount++;
                    if (callCount >= maxCallEdges) break;
                }
            }
            functionCount++;
        }
        decompiler.dispose();

        boolean callsTruncated = callCount >= maxCallEdges;
        String json = "{"
            + "\"schema_version\":\"1.0.0\","
            + "\"binary_name\":\"" + escape(currentProgram.getName()) + "\","
            + "\"language_id\":\"" + escape(currentProgram.getLanguageID().toString()) + "\","
            + "\"compiler_spec\":\"" + escape(currentProgram.getCompilerSpec().getCompilerSpecID().toString()) + "\","
            + "\"functions\":[" + functionsJson + "],"
            + "\"call_edges\":[" + callsJson + "],"
            + "\"limits\":{\"max_functions\":" + maxFunctions
            + ",\"max_call_edges\":" + maxCallEdges
            + ",\"decompile_functions\":" + decompileFunctions
            + ",\"max_pseudocode_chars\":" + maxPseudocodeChars
            + ",\"decompiled_functions\":" + pseudocodeCount + "},"
            + "\"truncation\":{\"functions_limit_reached\":" + functionsTruncated
            + ",\"call_edge_limit_reached\":" + callsTruncated
            + ",\"cancelled\":" + monitor.isCancelled() + "},"
            + "\"limitations\":[\"Static disassembler references are not proof of runtime execution.\","
            + "\"Decompiler output is C-like pseudocode, not original C/C++ source.\","
            + "\"Only prioritized functions within the configured pseudocode budget are decompiled.\","
            + "\"Function and call export is capped to protect worker resources.\"]"
            + "}";
        Files.writeString(output.toPath(), json, StandardCharsets.UTF_8);
    }
}
