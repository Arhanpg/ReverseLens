package io.reverselens.api;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.io.BufferedReader;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;
import java.util.regex.Pattern;

record DossierFile(String path, long sizeBytes, String sha256, String mediaType, String category, boolean previewable) {}
record DossierGraphInfo(String path, String graphType, String engineId, int nodeCount, int edgeCount, String sha256) {}
record DossierSummary(RunResponse run, List<DossierFile> files, List<DossierGraphInfo> graphs,
                      long totalBytes, int observationCount, List<DossierAnnotation> annotations) {}
record DossierPreview(String path, String content, String language, String sha256, long sizeBytes,
                      boolean secretsMasked, int lineCount) {}
record DossierObservation(String observationId, String engineId, String executionId, String capabilityClass,
                          String itemType, String title, String observedValue, String canonicalKey,
                          String confidence, String evidencePath, String evidenceSha256,
                          Map<String,Object> attributes) {}
record DossierSearchHit(String path, int lineNumber, String excerpt, String engineId, String sha256) {}
record DossierGraphNode(String id, String label, String nodeType, String evidencePath,
                        String evidenceSha256, Map<String,Object> attributes) {}
record DossierGraphEdge(String id, String source, String target, String label, String edgeType,
                        String evidencePath, String evidenceSha256, String validationStatus,
                        Map<String,Object> attributes) {}
record DossierGraph(String path, String graphType, String engineId, String sha256,
                    List<DossierGraphNode> nodes, List<DossierGraphEdge> edges, List<String> limitations) {}
record DossierAnnotation(UUID annotationId, UUID runId, String engineId, String evidencePath,
                         String evidenceSha256, String claimType, String severity, String title,
                         String notes, String confidence, String validationStatus, String reviewer,
                         Instant createdAt, Instant updatedAt) {}
record DossierAnnotationRequest(String engineId, String evidencePath, String evidenceSha256,
                                String claimType, String severity, String title, String notes,
                                String confidence, String validationStatus, String reviewer) {}
record DossierRunOption(UUID runId, UUID targetId, String status, String inputSha256,
                        Instant createdAt, List<String> engineIds) {}

@Service
class DossierService {
    private static final long PREVIEW_MAX_BYTES = 2L * 1024 * 1024;
    private static final long SEARCH_FILE_MAX_BYTES = 512L * 1024;
    private static final long SEARCH_TOTAL_MAX_BYTES = 24L * 1024 * 1024;
    private static final long HASH_FILE_MAX_BYTES = 40L * 1024 * 1024;
    private static final Set<String> TEXT_EXTENSIONS = Set.of("java","kt","smali","js","jsx","ts","tsx","mjs","cjs",
        "json","xml","yaml","yml","md","txt","py","c","h","cpp","hpp","rs","go","html","css","sql","log","hasm",
        "sh","properties","gradle","toml","ini","csv","proto");
    private static final Set<String> CLAIM_TYPES = Set.of("observation","hypothesis","finding");
    private static final Set<String> SEVERITIES = Set.of("informational","low","medium","high","critical","not_assessed");
    private static final Set<String> CONFIDENCES = Set.of("low","medium","high","unknown");
    private static final Set<String> VALIDATION_STATES = Set.of("unreviewed","confirmed","false_positive","accepted_risk","needs_more_evidence");
    private static final Pattern TOKEN_PATTERN = Pattern.compile("(?i)\\b(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,})\\b");
    private static final Pattern JWT_PATTERN = Pattern.compile("\\beyJ[A-Za-z0-9_-]{10,}\\.[A-Za-z0-9_-]{10,}\\.[A-Za-z0-9_-]{8,}\\b");
    private static final Pattern ASSIGNMENT_SECRET_PATTERN = Pattern.compile(
        "(?i)(\\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|password|passwd|secret|authorization)\\b[\\\"']?\\s*[:=]\\s*[\\\"']?)[^\\s,\\\"'}\\]]{8,}");

    private final JdbcTemplate jdbc;
    private final ObjectMapper mapper;
    private final RunService runs;

    DossierService(JdbcTemplate jdbc, ObjectMapper mapper, RunService runs) {
        this.jdbc = jdbc;
        this.mapper = mapper;
        this.runs = runs;
    }

    DossierSummary summary(UUID runId) throws IOException {
        RunResponse run = requireRun(runId);
        List<DossierFile> files = new ArrayList<>();
        List<DossierGraphInfo> graphs = new ArrayList<>();
        long totalBytes = 0;
        long totalHashedBytes = 0;
        long totalObservationBytes = 0;
        int observationCount = 0;
        for (OutputFile file : runs.files(runId)) {
            if (files.size() >= 10000) break;
            totalBytes += file.sizeBytes();
            String hash = null;
            if (file.sizeBytes() <= HASH_FILE_MAX_BYTES &&
                file.sizeBytes() <= 300L * 1024 * 1024 - totalHashedBytes) {
                hash = digest(runs.file(runId, file.path()));
                totalHashedBytes += file.sizeBytes();
            }
            files.add(new DossierFile(file.path(), file.sizeBytes(), hash, mediaType(file.path()),
                category(file.path()), isTextPath(file.path())));
            if (isObservationPath(file.path()) && file.sizeBytes() <= 20L * 1024 * 1024 &&
                file.sizeBytes() <= 60L * 1024 * 1024 - totalObservationBytes) {
                observationCount += readObservations(runId, file.path()).size();
                totalObservationBytes += file.sizeBytes();
            }
            if (isGraphPath(file.path())) graphs.add(graphInfo(runId, file.path(), hash));
        }
        return new DossierSummary(run, files, graphs, totalBytes, observationCount, annotations(runId));
    }

    DossierPreview preview(UUID runId, String relativePath, boolean revealSecrets) throws IOException {
        Path file = runs.file(runId, relativePath);
        if (!isTextPath(relativePath)) throw new IllegalArgumentException("This file type is not available in the text preview.");
        long size = Files.size(file);
        if (size > PREVIEW_MAX_BYTES) throw new IllegalArgumentException("File exceeds the 2 MiB preview limit; download it instead.");
        byte[] bytes = Files.readAllBytes(file);
        String raw;
        try {
            raw = StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(bytes)).toString();
        } catch (CharacterCodingException exc) {
            throw new IllegalArgumentException("File is not valid UTF-8 text and cannot be previewed.");
        }
        String content = revealSecrets ? raw : redactSecrets(raw);
        return new DossierPreview(relativePath, content, language(relativePath), sha256(bytes), size,
            !revealSecrets, (int) raw.lines().count());
    }

    List<DossierObservation> observations(UUID runId, String query, String engineId, String confidence, int limit) throws IOException {
        requireRun(runId);
        int max = Math.max(1, Math.min(limit, 5000));
        String needle = query == null ? "" : query.trim().toLowerCase(Locale.ROOT);
        if (needle.length() > 160) throw new IllegalArgumentException("Observation search text is too long.");
        if (confidence != null && !confidence.isBlank() && !CONFIDENCES.contains(confidence))
            throw new IllegalArgumentException("Unsupported confidence filter.");
        List<DossierObservation> result = new ArrayList<>();
        long totalReadBytes = 0;
        for (OutputFile file : runs.files(runId)) {
            if (!isObservationPath(file.path())) continue;
            if (file.sizeBytes() > 20L * 1024 * 1024 ||
                file.sizeBytes() > 60L * 1024 * 1024 - totalReadBytes) continue;
            totalReadBytes += file.sizeBytes();
            String sourceEngine = engineFromPath(file.path());
            if (engineId != null && !engineId.isBlank() && !sourceEngine.equals(engineId)) continue;
            for (DossierObservation item : readObservations(runId, file.path())) {
                if (confidence != null && !confidence.isBlank() && !confidence.equals(item.confidence())) continue;
                String text = (item.title() + " " + item.observedValue() + " " + item.canonicalKey() + " " + item.capabilityClass()).toLowerCase(Locale.ROOT);
                if (!needle.isEmpty() && !text.contains(needle)) continue;
                result.add(item);
                if (result.size() >= max) return result;
            }
        }
        return result;
    }

    List<DossierGraphInfo> graphs(UUID runId) throws IOException {
        requireRun(runId);
        List<DossierGraphInfo> result = new ArrayList<>();
        for (OutputFile file : runs.files(runId)) {
            if (isGraphPath(file.path())) {
                String hash = file.sizeBytes() <= HASH_FILE_MAX_BYTES ? digest(runs.file(runId, file.path())) : null;
                result.add(graphInfo(runId, file.path(), hash));
            }
        }
        return result;
    }

    DossierGraph graph(UUID runId, String relativePath) throws IOException {
        requireRun(runId);
        if (!isGraphPath(relativePath)) throw new IllegalArgumentException("Only graph JSON files can be opened in the graph viewer.");
        Path file = runs.file(runId, relativePath);
        if (Files.size(file) > 12L * 1024 * 1024) throw new IllegalArgumentException("Graph file exceeds the 12 MiB limit.");
        JsonNode root;
        try (var input = Files.newInputStream(file)) { root = mapper.readTree(input); }
        if (root == null || !root.isObject()) throw new IllegalArgumentException("Graph artifact is not a JSON object.");
        String graphHash = digest(file);
        String engine = engineFromPath(relativePath);
        JsonNode nodeArray = root.path("nodes"), edgeArray = root.path("edges");
        if (!nodeArray.isArray() && root.path("elements").path("nodes").isArray()) {
            nodeArray = root.path("elements").path("nodes");
            edgeArray = root.path("elements").path("edges");
        }
        List<DossierGraphNode> nodes = new ArrayList<>();
        List<DossierGraphEdge> edges = new ArrayList<>();
        if (nodeArray.isArray()) {
            int index = 0;
            for (JsonNode node : nodeArray) {
                if (nodes.size() >= 20000) break;
                JsonNode data = node.has("data") ? node.path("data") : node;
                String id = firstTextAny(data, "id", "entry", "key");
                if (id.isBlank()) id = "node-" + (++index);
                String label = firstTextAny(data, "label", "name", "title");
                if (label.isBlank()) label = id;
                nodes.add(new DossierGraphNode(id, label, firstText(data, "type", "node_type"),
                    relativePath, graphHash, toMap(data)));
            }
        }
        if (edgeArray.isArray()) {
            int index = 0;
            for (JsonNode edge : edgeArray) {
                if (edges.size() >= 50000) break;
                JsonNode data = edge.has("data") ? edge.path("data") : edge;
                String source = firstTextAny(data, "source", "from", "caller");
                String target = firstTextAny(data, "target", "to", "callee");
                if (source.isBlank() || target.isBlank()) continue;
                String evidencePath = firstText(data, "evidence_path", "evidencePath");
                String evidenceHash = firstText(data, "evidence_sha256", "evidenceSha256");
                String validation = firstText(data, "validation_status", "validationStatus");
                if (!evidencePath.isBlank()) {
                    String fullPath = evidencePath.startsWith("engines/") ? evidencePath : enginePrefix(relativePath) + evidencePath;
                    try {
                        Path evidenceFile = runs.file(runId, fullPath);
                        String actual = digest(evidenceFile);
                        if (!evidenceHash.isBlank() && !actual.equalsIgnoreCase(evidenceHash)) continue;
                        evidencePath = fullPath;
                        evidenceHash = actual;
                    } catch (IllegalArgumentException missingEvidence) {
                        continue;
                    }
                } else {
                    evidencePath = relativePath;
                    evidenceHash = graphHash;
                    validation = "graph_export_only";
                }
                String id = firstTextAny(data, "id", "edge_id");
                if (id.isBlank()) id = "edge-" + (++index);
                edges.add(new DossierGraphEdge(id, source, target, firstText(data, "label", "name"),
                    firstText(data, "type", "edge_type"), evidencePath, evidenceHash,
                    validation.isBlank() ? "unreviewed_graph_edge" : validation, toMap(data)));
            }
        }
        List<String> limitations = new ArrayList<>();
        JsonNode limits = root.path("limitations");
        if (limits.isArray()) limits.forEach(item -> limitations.add(item.asText()));
        return new DossierGraph(relativePath, firstText(root, "graph_type", "graphType", graphType(relativePath)),
            engine, graphHash, nodes, edges, limitations);
    }

    List<DossierSearchHit> search(UUID runId, String query, String engineId, boolean revealSecrets, int limit) throws IOException {
        requireRun(runId);
        String needle = query == null ? "" : query.trim().toLowerCase(Locale.ROOT);
        if (needle.length() < 2) throw new IllegalArgumentException("Enter at least two characters to search.");
        if (needle.length() > 120) throw new IllegalArgumentException("Search text must not exceed 120 characters.");
        int max = Math.max(1, Math.min(limit, 100));
        long scanned = 0;
        List<DossierSearchHit> hits = new ArrayList<>();
        for (OutputFile output : runs.files(runId)) {
            if (!isTextPath(output.path()) || output.sizeBytes() > SEARCH_FILE_MAX_BYTES) continue;
            String engine = engineFromPath(output.path());
            if (engineId != null && !engineId.isBlank() && !engine.equals(engineId)) continue;
            if (output.sizeBytes() > SEARCH_TOTAL_MAX_BYTES - scanned) break;
            Path file = runs.file(runId, output.path());
            scanned += output.sizeBytes();
            String hash = digest(file);
            try (BufferedReader reader = Files.newBufferedReader(file, StandardCharsets.UTF_8)) {
                String line;
                int lineNumber = 0;
                while ((line = reader.readLine()) != null) {
                    lineNumber++;
                    if (line.toLowerCase(Locale.ROOT).contains(needle)) {
                        hits.add(new DossierSearchHit(output.path(), lineNumber,
                            truncate(revealSecrets ? line : redactSecrets(line), 600), engine, hash));
                        if (hits.size() >= max) return hits;
                    }
                }
            } catch (IOException ignored) {
                // A malformed text artifact must not fail an entire workspace search.
            }
        }
        return hits;
    }

    List<DossierRunOption> comparisonOptions(UUID runId) {
        requireRun(runId);
        return jdbc.query("SELECT id FROM analysis_runs WHERE id<>? ORDER BY created_at DESC LIMIT 50",
            (rs,n) -> rs.getObject(1, UUID.class), runId).stream().map(runs::get).filter(Objects::nonNull)
            .map(run -> new DossierRunOption(run.id(), run.targetId(), run.status(), run.inputSha256(), run.createdAt(), run.engineIds()))
            .toList();
    }

    Map<String,Object> compare(UUID leftId, UUID rightId) throws IOException {
        RunResponse left = requireRun(leftId), right = requireRun(rightId);
        if (!left.targetId().equals(right.targetId())) {
            throw new IllegalArgumentException("Build/version comparisons require runs from the same target.");
        }
        Map<String,FileFingerprint> a = fingerprints(leftId), b = fingerprints(rightId);
        Set<String> paths = new TreeSet<>();
        paths.addAll(a.keySet()); paths.addAll(b.keySet());
        List<Map<String,Object>> added = new ArrayList<>(), removed = new ArrayList<>(), changed = new ArrayList<>();
        int unchanged = 0;
        for (String path : paths) {
            FileFingerprint before = a.get(path), after = b.get(path);
            if (before == null) added.add(fileChange(path, null, after, "added"));
            else if (after == null) removed.add(fileChange(path, before, null, "removed"));
            else if (before.sha256 != null && after.sha256 != null && !before.sha256.equals(after.sha256))
                changed.add(fileChange(path, before, after, "changed"));
            else if (before.sizeBytes != after.sizeBytes)
                changed.add(fileChange(path, before, after, "size_changed_hash_unavailable"));
            else unchanged++;
        }
        Map<String,DossierObservation> leftObs = observationMap(leftId), rightObs = observationMap(rightId);
        List<DossierObservation> newObs = new ArrayList<>(), missingObs = new ArrayList<>();
        rightObs.forEach((key,value) -> { if (!leftObs.containsKey(key)) newObs.add(value); });
        leftObs.forEach((key,value) -> { if (!rightObs.containsKey(key)) missingObs.add(value); });
        Map<String,Object> fileChanges = new LinkedHashMap<>();
        fileChanges.put("added", limited(added)); fileChanges.put("removed", limited(removed)); fileChanges.put("changed", limited(changed));
        fileChanges.put("unchanged", unchanged); fileChanges.put("addedCount", added.size());
        fileChanges.put("removedCount", removed.size()); fileChanges.put("changedCount", changed.size());
        Map<String,Object> observationChanges = new LinkedHashMap<>();
        observationChanges.put("added", limited(newObs)); observationChanges.put("removed", limited(missingObs));
        observationChanges.put("addedCount", newObs.size()); observationChanges.put("removedCount", missingObs.size());
        observationChanges.put("leftCount", leftObs.size()); observationChanges.put("rightCount", rightObs.size());
        Map<String,Object> result = new LinkedHashMap<>();
        result.put("leftRun", left); result.put("rightRun", right);
        result.put("sameInputHash", left.inputSha256().equalsIgnoreCase(right.inputSha256()));
        result.put("fileChanges", fileChanges); result.put("observationChanges", observationChanges);
        result.put("limitations", List.of(
            "Observation comparison uses engine, capability class and canonical key; it is not a source-level semantic diff.",
            "Files above the hashing limit are compared by size only and are not declared byte-identical.",
            "Different engine versions and configurations can change outputs for the same input."
        ));
        return result;
    }

    Map<String,Object> reportJson(UUID runId) throws IOException {
        DossierSummary value = summary(runId);
        Map<String,Object> result = new LinkedHashMap<>();
        result.put("schema_version", "1.0.0");
        result.put("report_id", "dossier-" + runId);
        result.put("generated_at", Instant.now().toString());
        result.put("run", value.run());
        result.put("summary", Map.of("files", value.files().size(), "bytes", value.totalBytes(),
            "observations", value.observationCount(), "graphs", value.graphs().size(), "annotations", value.annotations().size()));
        result.put("observations", observations(runId, null, null, null, 5000));
        result.put("annotations", value.annotations());
        result.put("graphs", value.graphs());
        result.put("limitations", limitations());
        return result;
    }

    String reportMarkdown(UUID runId) throws IOException {
        DossierSummary value = summary(runId);
        List<DossierObservation> observed = observations(runId, null, null, null, 5000);
        StringBuilder out = new StringBuilder();
        out.append("# ReverseLens Evidence Dossier\n\n");
        out.append("- Run: ").append(runId).append("\n");
        out.append("- Target: ").append(value.run().targetId()).append("\n");
        out.append("- Status: ").append(value.run().status()).append("\n");
        out.append("- Input SHA-256: ").append(value.run().inputSha256()).append("\n");
        out.append("- Generated: ").append(Instant.now()).append("\n\n");
        out.append("## Execution matrix\n\n| Engine | Status | Version | Duration ms | Output bytes |\n|---|---|---|---:|---:|\n");
        for (ExecutionResponse execution : value.run().executions()) {
            out.append("| ").append(execution.engineId()).append(" | ").append(execution.status()).append(" | ")
                .append(nullSafe(execution.toolVersion())).append(" | ")
                .append(execution.durationMs() == null ? "—" : execution.durationMs()).append(" | ")
                .append(execution.outputBytes() == null ? "—" : execution.outputBytes()).append(" |\n");
        }
        out.append("\n## Analyst-reviewed findings\n\n");
        List<DossierAnnotation> confirmed = value.annotations().stream()
            .filter(item -> "finding".equals(item.claimType()) && "confirmed".equals(item.validationStatus())).toList();
        if (confirmed.isEmpty()) out.append("No analyst-confirmed findings are recorded for this run.\n");
        for (DossierAnnotation item : confirmed) {
            out.append("### ").append(redactSecrets(item.title())).append("\n\n");
            out.append("- Severity: ").append(item.severity()).append("\n");
            out.append("- Confidence: ").append(item.confidence()).append("\n");
            out.append("- Evidence: ").append(item.evidencePath()).append(" (SHA-256 ").append(item.evidenceSha256()).append(")\n\n");
            if (item.notes() != null && !item.notes().isBlank()) out.append(redactSecrets(item.notes())).append("\n\n");
        }
        out.append("## Hypotheses and observations\n\n");
        for (DossierAnnotation item : value.annotations()) {
            if ("finding".equals(item.claimType()) && "confirmed".equals(item.validationStatus())) continue;
            out.append("- ").append(redactSecrets(item.title())).append(" — ").append(item.claimType())
                .append(", ").append(item.confidence()).append(", ").append(item.validationStatus())
                .append("; evidence ").append(item.evidencePath()).append("\n");
            if (item.notes() != null && !item.notes().isBlank()) out.append("  - ").append(redactSecrets(item.notes())).append("\n");
        }
        out.append("\n## Observation inventory\n\n");
        for (DossierObservation item : observed) {
            out.append("- ").append(item.engineId()).append(" / ").append(item.capabilityClass()).append(" / ")
                .append(item.confidence()).append(": ").append(redactSecrets(item.title())).append(" — ")
                .append(redactSecrets(item.observedValue())).append("\n");
            out.append("  - Evidence: ").append(item.evidencePath()).append(" (SHA-256 ").append(item.evidenceSha256()).append(")\n");
        }
        out.append("\n## Graph artifacts\n\n");
        if (value.graphs().isEmpty()) out.append("No graph artifacts were produced by the selected engines.\n");
        for (DossierGraphInfo graph : value.graphs()) {
            out.append("- ").append(graph.graphType()).append(": ").append(graph.path()).append(" — ")
                .append(graph.nodeCount()).append(" nodes, ").append(graph.edgeCount()).append(" edges\n");
        }
        out.append("\n## Limitations\n\n");
        for (String item : limitations()) out.append("- ").append(item).append("\n");
        out.append("- Decompiled/reconstructed material is not guaranteed to match original source.\n");
        out.append("- Unreviewed observations and hypotheses are not reported as confirmed vulnerabilities.\n");
        return out.toString();
    }

    Map<String,Object> reportSarif(UUID runId) {
        RunResponse run = requireRun(runId);
        List<DossierAnnotation> confirmed = new ArrayList<>();
        for (DossierAnnotation item : annotations(runId)) {
            if (!"finding".equals(item.claimType()) || !"confirmed".equals(item.validationStatus())) continue;
            try {
                Path evidence = runs.file(runId, item.evidencePath());
                if (Files.size(evidence) <= 100L * 1024 * 1024 &&
                    digest(evidence).equalsIgnoreCase(item.evidenceSha256())) confirmed.add(item);
            } catch (IOException | IllegalArgumentException ignored) {
                // Missing or changed evidence must never be exported as a confirmed result.
            }
        }
        Map<String,Map<String,Object>> rules = new LinkedHashMap<>();
        List<Map<String,Object>> results = new ArrayList<>(), artifacts = new ArrayList<>();
        for (DossierAnnotation item : confirmed) {
            String rule = ruleId(item.engineId(), item.title());
            rules.putIfAbsent(rule, Map.of("id", rule,
                "shortDescription", Map.of("text", truncate(redactSecrets(item.title()), 300)),
                "help", Map.of("text", truncate(redactSecrets(item.notes()), 2000))));
            Map<String,Object> properties = new LinkedHashMap<>();
            properties.put("runId", runId.toString()); properties.put("engineId", nullSafe(item.engineId()));
            properties.put("evidenceSha256", item.evidenceSha256()); properties.put("confidence", item.confidence());
            properties.put("validationStatus", item.validationStatus()); properties.put("reviewer", nullSafe(item.reviewer()));
            results.add(Map.of("ruleId", rule, "level", sarifLevel(item.severity()),
                "message", Map.of("text", truncate(redactSecrets(item.title() + ". " + nullSafe(item.notes())), 4000)),
                "locations", List.of(Map.of("physicalLocation", Map.of("artifactLocation", Map.of("uri", item.evidencePath())))),
                "properties", properties));
            artifacts.add(Map.of("location", Map.of("uri", item.evidencePath()),
                "hashes", Map.of("sha-256", item.evidenceSha256())));
        }
        Map<String,Object> driver = new LinkedHashMap<>();
        driver.put("name", "ReverseLens"); driver.put("version", "phase-5");
        driver.put("informationUri", "https://github.com/Arhanpg/ReverseLens");
        driver.put("rules", new ArrayList<>(rules.values()));
        Map<String,Object> sarifRun = new LinkedHashMap<>();
        sarifRun.put("tool", Map.of("driver", driver)); sarifRun.put("results", results);
        sarifRun.put("artifacts", artifacts.stream().distinct().toList());
        sarifRun.put("properties", Map.of("runId", runId.toString(), "inputSha256", run.inputSha256(),
            "confirmedFindingCount", results.size(), "note", "Only analyst-confirmed findings are exported as SARIF results."));
        return Map.of("$schema", "https://json.schemastore.org/sarif-2.1.0.json", "version", "2.1.0", "runs", List.of(sarifRun));
    }

    List<DossierAnnotation> annotations(UUID runId) {
        requireRun(runId);
        return jdbc.query("""
            SELECT id,run_id,engine_id,evidence_path,evidence_sha256,claim_type,severity,title,notes,
                   confidence,validation_status,reviewer,created_at,updated_at
            FROM dossier_annotations WHERE run_id=? ORDER BY updated_at DESC
            """, (rs,n) -> annotationRow(rs), runId);
    }

    @Transactional
    DossierAnnotation createAnnotation(UUID runId, DossierAnnotationRequest request) throws IOException {
        requireRun(runId);
        AnnotationValues value = validateAnnotation(runId, request);
        UUID id = UUID.randomUUID();
        Timestamp now = Timestamp.from(Instant.now());
        jdbc.update("""
            INSERT INTO dossier_annotations(
              id,run_id,engine_id,evidence_path,evidence_sha256,claim_type,severity,title,notes,
              confidence,validation_status,reviewer,created_at,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, id, runId, value.engineId, value.evidencePath, value.evidenceSha256,
            value.claimType, value.severity, value.title, value.notes, value.confidence,
            value.validationStatus, value.reviewer, now, now);
        return annotation(runId, id);
    }

    @Transactional
    DossierAnnotation updateAnnotation(UUID runId, UUID annotationId, DossierAnnotationRequest request) throws IOException {
        requireRun(runId);
        if (findAnnotation(runId, annotationId) == null) throw new IllegalArgumentException("Annotation not found.");
        AnnotationValues value = validateAnnotation(runId, request);
        int count = jdbc.update("""
            UPDATE dossier_annotations SET engine_id=?,evidence_path=?,evidence_sha256=?,claim_type=?,
              severity=?,title=?,notes=?,confidence=?,validation_status=?,reviewer=?,updated_at=NOW()
            WHERE id=? AND run_id=?
            """, value.engineId, value.evidencePath, value.evidenceSha256, value.claimType,
            value.severity, value.title, value.notes, value.confidence, value.validationStatus,
            value.reviewer, annotationId, runId);
        if (count != 1) throw new IllegalArgumentException("Annotation not found.");
        return annotation(runId, annotationId);
    }

    @Transactional
    void deleteAnnotation(UUID runId, UUID annotationId) {
        requireRun(runId);
        if (jdbc.update("DELETE FROM dossier_annotations WHERE id=? AND run_id=?", annotationId, runId) != 1)
            throw new IllegalArgumentException("Annotation not found.");
    }

    private AnnotationValues validateAnnotation(UUID runId, DossierAnnotationRequest request) throws IOException {
        if (request == null) throw new IllegalArgumentException("Annotation payload is required.");
        String claim = choice(request.claimType(), CLAIM_TYPES, "claim type");
        String severity = choice(request.severity(), SEVERITIES, "severity");
        String confidence = choice(request.confidence(), CONFIDENCES, "confidence");
        String validation = choice(request.validationStatus(), VALIDATION_STATES, "validation status");
        String title = requireText(request.title(), "Title", 300);
        String notes = truncate(request.notes(), 4000), reviewer = truncate(request.reviewer(), 200);
        if ("finding".equals(claim) && "confirmed".equals(validation) &&
            (reviewer.isBlank() || notes.isBlank() || "not_assessed".equals(severity))) {
            throw new IllegalArgumentException("A confirmed finding requires reviewer, analyst notes and an assessed severity.");
        }
        String path = requireText(request.evidencePath(), "Evidence path", 2048);
        String engineId = truncate(request.engineId(), 64);
        if (!engineId.isBlank() && !requireRun(runId).engineIds().contains(engineId)) {
            throw new IllegalArgumentException("Annotation engineId is not part of this run.");
        }
        if (!engineId.isBlank() && !path.startsWith("engines/" + engineId + "/")) {
            throw new IllegalArgumentException("Evidence path does not belong to the selected engine.");
        }
        String expected = requireText(request.evidenceSha256(), "Evidence SHA-256", 64).toLowerCase(Locale.ROOT);
        if (!expected.matches("[a-f0-9]{64}")) throw new IllegalArgumentException("Evidence SHA-256 must contain 64 hexadecimal characters.");
        Path evidence = runs.file(runId, path);
        if (Files.size(evidence) > 100L * 1024 * 1024) throw new IllegalArgumentException("Evidence file exceeds the 100 MiB verification limit.");
        if (!digest(evidence).equals(expected)) throw new IllegalArgumentException("Evidence SHA-256 does not match the current run artifact.");
        return new AnnotationValues(engineId, path, expected, claim, severity,
            title, notes, confidence, validation, reviewer);
    }

    private DossierAnnotation annotation(UUID runId, UUID id) {
        DossierAnnotation value = findAnnotation(runId, id);
        if (value == null) throw new IllegalArgumentException("Annotation not found.");
        return value;
    }
    private DossierAnnotation findAnnotation(UUID runId, UUID id) {
        List<DossierAnnotation> values = jdbc.query("""
            SELECT id,run_id,engine_id,evidence_path,evidence_sha256,claim_type,severity,title,notes,
                   confidence,validation_status,reviewer,created_at,updated_at
            FROM dossier_annotations WHERE id=? AND run_id=?
            """, (rs,n) -> annotationRow(rs), id, runId);
        return values.stream().findFirst().orElse(null);
    }
    private static DossierAnnotation annotationRow(java.sql.ResultSet rs) throws java.sql.SQLException {
        return new DossierAnnotation(rs.getObject("id", UUID.class), rs.getObject("run_id", UUID.class),
            rs.getString("engine_id"), rs.getString("evidence_path"), rs.getString("evidence_sha256"),
            rs.getString("claim_type"), rs.getString("severity"), rs.getString("title"), rs.getString("notes"),
            rs.getString("confidence"), rs.getString("validation_status"), rs.getString("reviewer"),
            rs.getTimestamp("created_at").toInstant(), rs.getTimestamp("updated_at").toInstant());
    }

    private Map<String,FileFingerprint> fingerprints(UUID runId) throws IOException {
        Map<String,FileFingerprint> result = new TreeMap<>();
        long totalHashed = 0;
        for (OutputFile file : runs.files(runId)) {
            if (file.path().startsWith("input/") || file.path().startsWith("reports/") || result.size() >= 5000) continue;
            String hash = null;
            if (file.sizeBytes() <= HASH_FILE_MAX_BYTES && file.sizeBytes() <= 300L * 1024 * 1024 - totalHashed) {
                hash = digest(runs.file(runId, file.path()));
                totalHashed += file.sizeBytes();
            }
            result.put(file.path(), new FileFingerprint(file.sizeBytes(), hash));
        }
        return result;
    }
    private Map<String,DossierObservation> observationMap(UUID runId) throws IOException {
        Map<String,DossierObservation> result = new TreeMap<>();
        for (DossierObservation item : observations(runId, null, null, null, 20000)) {
            result.putIfAbsent(item.engineId() + "|" + item.capabilityClass() + "|" + item.canonicalKey(), item);
        }
        return result;
    }
    private List<DossierObservation> readObservations(UUID runId, String path) throws IOException {
        Path file = runs.file(runId, path);
        if (Files.size(file) > 20L * 1024 * 1024) return List.of();
        JsonNode array;
        try (var input = Files.newInputStream(file)) { array = mapper.readTree(input); }
        if (array == null || !array.isArray()) return List.of();
        String engine = engineFromPath(path), prefix = enginePrefix(path);
        List<DossierObservation> result = new ArrayList<>();
        for (JsonNode item : array) {
            String evidence = item.path("evidence_path").asText(path);
            if (!evidence.startsWith("engines/")) evidence = prefix + evidence;
            result.add(new DossierObservation(item.path("observation_id").asText(""), engine,
                item.path("execution_id").asText(""), item.path("capability_class").asText("other"),
                item.path("item_type").asText("other"), item.path("title").asText(""),
                item.path("observed_value").asText(""), item.path("canonical_key").asText(""),
                item.path("confidence").asText("unknown"), evidence, item.path("evidence_sha256").asText(""),
                toMap(item.path("attributes"))));
        }
        return result;
    }
    private DossierGraphInfo graphInfo(UUID runId, String path, String hash) throws IOException {
        Path file = runs.file(runId, path);
        if (Files.size(file) > 12L * 1024 * 1024) return new DossierGraphInfo(path, graphType(path), engineFromPath(path), 0, 0, hash);
        JsonNode root;
        try (var input = Files.newInputStream(file)) { root = mapper.readTree(input); }
        JsonNode nodes = root.path("nodes"), edges = root.path("edges");
        if (!nodes.isArray()) nodes = root.path("elements").path("nodes");
        if (!edges.isArray()) edges = root.path("elements").path("edges");
        return new DossierGraphInfo(path, firstText(root, "graph_type", "graphType", graphType(path)),
            engineFromPath(path), nodes.isArray() ? nodes.size() : 0, edges.isArray() ? edges.size() : 0, hash);
    }
    private RunResponse requireRun(UUID id) {
        RunResponse run = runs.get(id);
        if (run == null) throw new IllegalArgumentException("Run not found.");
        return run;
    }
    private static Map<String,Object> fileChange(String path, FileFingerprint before, FileFingerprint after, String state) {
        Map<String,Object> item = new LinkedHashMap<>();
        item.put("path", path); item.put("change", state);
        item.put("beforeSizeBytes", before == null ? null : before.sizeBytes);
        item.put("afterSizeBytes", after == null ? null : after.sizeBytes);
        item.put("beforeSha256", before == null ? null : before.sha256);
        item.put("afterSha256", after == null ? null : after.sha256);
        return item;
    }
    private static List<?> limited(List<?> list) { return list.size() <= 500 ? list : list.subList(0, 500); }
    private static boolean isObservationPath(String path) {
        return path.startsWith("engines/") && path.endsWith("/normalized-observations.json");
    }
    private static boolean isGraphPath(String path) {
        return path.startsWith("engines/") && path.contains("/graphs/") && path.toLowerCase(Locale.ROOT).endsWith(".json");
    }
    private static boolean isTextPath(String path) {
        int dot = path.lastIndexOf('.');
        return dot > path.lastIndexOf('/') && dot >= 0 && TEXT_EXTENSIONS.contains(path.substring(dot + 1).toLowerCase(Locale.ROOT));
    }
    private static String engineFromPath(String path) {
        if (!path.startsWith("engines/")) return "";
        String[] parts = path.split("/");
        return parts.length > 1 ? parts[1] : "";
    }
    private static String enginePrefix(String path) {
        String engine = engineFromPath(path);
        return engine.isBlank() ? "" : "engines/" + engine + "/";
    }
    private static String category(String path) {
        if (path.contains("/graphs/")) return "graph";
        if (path.endsWith("/normalized-observations.json")) return "normalized";
        if (isCodePath(path)) return "code";
        if (path.contains("/logs/")) return "log";
        if (path.startsWith("input/")) return "input";
        return path.endsWith(".json") ? "data" : "artifact";
    }
    private static boolean isCodePath(String path) {
        String lower = path.toLowerCase(Locale.ROOT);
        return lower.endsWith(".java") || lower.endsWith(".kt") || lower.endsWith(".js") ||
            lower.endsWith(".ts") || lower.endsWith(".tsx") || lower.endsWith(".smali") || lower.endsWith(".hasm");
    }
    private static String mediaType(String path) {
        String lower = path.toLowerCase(Locale.ROOT);
        if (lower.endsWith(".json")) return "application/json";
        if (lower.endsWith(".xml")) return "application/xml";
        if (lower.endsWith(".html")) return "text/html";
        if (lower.endsWith(".md")) return "text/markdown";
        if (lower.endsWith(".png")) return "image/png";
        if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) return "image/jpeg";
        if (isCodePath(path) || lower.endsWith(".py") || lower.endsWith(".c") || lower.endsWith(".h")) return "text/plain";
        return "application/octet-stream";
    }
    private static String language(String path) {
        String lower = path.toLowerCase(Locale.ROOT);
        if (lower.endsWith(".java")) return "java";
        if (lower.endsWith(".kt")) return "kotlin";
        if (lower.endsWith(".js") || lower.endsWith(".jsx") || lower.endsWith(".mjs") || lower.endsWith(".cjs")) return "javascript";
        if (lower.endsWith(".ts") || lower.endsWith(".tsx")) return "typescript";
        if (lower.endsWith(".json")) return "json";
        if (lower.endsWith(".xml")) return "xml";
        if (lower.endsWith(".html")) return "html";
        if (lower.endsWith(".css")) return "css";
        if (lower.endsWith(".py")) return "python";
        if (lower.endsWith(".smali") || lower.endsWith(".hasm")) return "java";
        if (lower.endsWith(".sql")) return "sql";
        if (lower.endsWith(".yaml") || lower.endsWith(".yml")) return "yaml";
        if (lower.endsWith(".md")) return "markdown";
        if (lower.endsWith(".sh")) return "shell";
        if (lower.endsWith(".c") || lower.endsWith(".h") || lower.endsWith(".cpp") || lower.endsWith(".hpp")) return "cpp";
        return "plaintext";
    }
    private static String graphType(String path) {
        String name = Path.of(path).getFileName().toString().toLowerCase(Locale.ROOT);
        if (name.contains("call")) return "call_graph";
        if (name.contains("dependency")) return "dependency_graph";
        if (name.contains("route")) return "route_graph";
        if (name.contains("network")) return "network_graph";
        return "architecture_graph";
    }
    static String redactSecrets(String value) {
        if (value == null) return "";
        String redacted = TOKEN_PATTERN.matcher(value).replaceAll("[REDACTED_CANDIDATE]");
        redacted = JWT_PATTERN.matcher(redacted).replaceAll("[REDACTED_JWT]");
        return ASSIGNMENT_SECRET_PATTERN.matcher(redacted).replaceAll("$1[REDACTED_CANDIDATE]");
    }
    static String sarifLevel(String severity) {
        return switch (severity == null ? "not_assessed" : severity) {
            case "critical", "high" -> "error";
            case "medium" -> "warning";
            case "low", "informational" -> "note";
            default -> "none";
        };
    }
    private static String ruleId(String engine, String title) {
        return "RL-" + sha256((nullSafe(engine) + ":" + nullSafe(title)).getBytes(StandardCharsets.UTF_8)).substring(0, 12).toUpperCase(Locale.ROOT);
    }
    private static String choice(String value, Set<String> allowed, String label) {
        if (value == null || !allowed.contains(value)) throw new IllegalArgumentException("Unsupported " + label + ".");
        return value;
    }
    private static String requireText(String value, String label, int max) {
        if (value == null || value.isBlank() || value.length() > max) throw new IllegalArgumentException(label + " is required and limited to " + max + " characters.");
        return value.trim();
    }
    private static String firstTextAny(JsonNode node, String... fields) {
        for (String field : fields) {
            String value = node.path(field).asText("");
            if (!value.isBlank()) return value;
        }
        return "";
    }
    private static String firstText(JsonNode node, String first, String second, String fallback) {
        String value = node.path(first).asText("");
        if (value.isBlank()) value = node.path(second).asText("");
        return value.isBlank() ? fallback : value;
    }
    private static String firstText(JsonNode node, String first, String second) { return firstText(node, first, second, ""); }
    private static Map<String,Object> toMap(JsonNode node) {
        if (node == null || !node.isObject()) return Map.of();
        try { return new LinkedHashMap<>(new ObjectMapper().convertValue(node, Map.class)); }
        catch (IllegalArgumentException exc) { return Map.of(); }
    }
    private static String digest(Path file) throws IOException {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            try (var input = Files.newInputStream(file)) {
                byte[] buffer = new byte[65536];
                int count;
                while ((count = input.read(buffer)) != -1) digest.update(buffer, 0, count);
            }
            return HexFormat.of().formatHex(digest.digest());
        } catch (java.security.NoSuchAlgorithmException exc) { throw new IllegalStateException(exc); }
    }
    private static String sha256(byte[] bytes) {
        try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes)); }
        catch (java.security.NoSuchAlgorithmException exc) { throw new IllegalStateException(exc); }
    }
    private static String truncate(String value, int max) {
        return value == null ? "" : value.substring(0, Math.min(max, value.length()));
    }
    private static String nullSafe(String value) { return value == null ? "" : value; }
    private static List<String> limitations() {
        return List.of(
            "Decompiled/reconstructed code is not guaranteed to match original source.",
            "Graph topology is limited to evidence emitted by selected engines.",
            "Static call/dependency edges are not proof of runtime execution.",
            "Only analyst-confirmed findings are exported as SARIF results."
        );
    }
    private record AnnotationValues(String engineId, String evidencePath, String evidenceSha256,
                                    String claimType, String severity, String title, String notes,
                                    String confidence, String validationStatus, String reviewer) {}
    private record FileFingerprint(long sizeBytes, String sha256) {}
}
