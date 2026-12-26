package io.reverselens.api;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import org.yaml.snakeyaml.Yaml;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.sql.Timestamp;
import java.time.Duration;
import java.time.Instant;
import java.util.*;
import java.util.regex.Pattern;

record DesktopTargetRequest(
    String displayName, String packageId, List<String> processNames,
    String authorizationBasis, String authorizationReference,
    Boolean authorizationConfirmed, Instant authorizationExpiresAt,
    String applicationId, String installationMode
) {
    DesktopTargetRequest(
        String displayName, String packageId, List<String> processNames,
        String authorizationBasis, String authorizationReference,
        Boolean authorizationConfirmed, Instant authorizationExpiresAt
    ) {
        this(displayName, packageId, processNames, authorizationBasis, authorizationReference,
            authorizationConfirmed, authorizationExpiresAt, null, null);
    }
}

record DesktopTargetResponse(
    UUID id, String applicationId, String displayName, String packageId,
    String category, String installationMode, String testProfileId,
    List<String> processNames, String authorizationBasis,
    Instant authorizationExpiresAt, String status, Instant createdAt
) {}

record DesktopSessionRequest(
    List<String> engineIds, Integer durationSeconds, Boolean captureProcmon,
    Boolean installIfMissing, Boolean uninstallAfter, Boolean preinstalledOnly
) {
    DesktopSessionRequest(
        List<String> engineIds, Integer durationSeconds, Boolean captureProcmon,
        Boolean installIfMissing, Boolean uninstallAfter
    ) {
        this(engineIds, durationSeconds, captureProcmon, installIfMissing, uninstallAfter, false);
    }
}

record DesktopSessionResponse(
    UUID id, UUID desktopTargetId, String status, List<String> engineIds,
    int durationSeconds, boolean captureProcmon, boolean installIfMissing,
    boolean uninstallAfter, boolean preinstalledOnly, String hostLabel,
    Map<String,Object> manifest, String errorSummary,
    Instant createdAt, Instant startedAt, Instant finishedAt
) {}

record DesktopWorkerUpdate(String status, String hostLabel, Map<String,Object> manifest, String errorSummary) {}

record DesktopCatalogEntry(
    String applicationId, String displayName, String category,
    String installationMode, String packageId, String testProfileId,
    List<String> primaryProcesses, List<String> allowedEngines
) {
    boolean supportsWinget() {
        return "winget_or_preinstalled".equals(installationMode) && packageId != null && !packageId.isBlank();
    }
}

final class DesktopCatalogLoader {
    private static volatile Map<String, DesktopCatalogEntry> cachedById;
    private static volatile Map<String, DesktopCatalogEntry> cachedByPackage;

    private DesktopCatalogLoader() {}

    static Path resolveCatalogPath() {
        String configured = System.getProperty("reverselens.desktop-catalog-path",
            System.getenv("REVERSE_LENS_DESKTOP_CATALOG_PATH"));
        List<Path> candidates = new ArrayList<>();
        if (configured != null && !configured.isBlank()) {
            candidates.add(Path.of(configured));
        }
        candidates.add(Path.of("desktop-runner/config/desktop_targets.yaml"));
        candidates.add(Path.of("../desktop-runner/config/desktop_targets.yaml"));
        for (Path candidate : candidates) {
            if (Files.isRegularFile(candidate)) {
                return candidate;
            }
        }
        throw new IllegalStateException(
            "Unable to locate central desktop target catalog desktop-runner/config/desktop_targets.yaml");
    }

    @SuppressWarnings("unchecked")
    private static synchronized void ensureLoaded() {
        if (cachedById != null && cachedByPackage != null) {
            return;
        }
        Path path = resolveCatalogPath();
        Map<String, DesktopCatalogEntry> byId = new LinkedHashMap<>();
        Map<String, DesktopCatalogEntry> byPkg = new LinkedHashMap<>();
        try (InputStream in = Files.newInputStream(path)) {
            Object loaded = new Yaml().load(in);
            if (!(loaded instanceof Map<?,?> root)) {
                throw new IllegalStateException("Desktop target catalog must be a YAML mapping.");
            }
            Object rawTargets = root.get("targets");
            if (!(rawTargets instanceof List<?> targets)) {
                throw new IllegalStateException("Desktop target catalog is missing 'targets' list.");
            }
            for (Object raw : targets) {
                if (!(raw instanceof Map<?,?> map)) continue;
                String appId = str(map.get("application_id"));
                String display = str(map.get("display_name"));
                String category = str(map.get("category"));
                Map<?,?> inst = map.get("installation") instanceof Map<?,?> m ? m : Map.of();
                String mode = str(inst.get("mode"));
                String pkg = inst.get("package_id") == null ? null : str(inst.get("package_id"));
                Map<?,?> tp = map.get("test_profile") instanceof Map<?,?> m ? m : Map.of();
                String profileId = str(tp.get("profile_id"));
                Map<?,?> procs = map.get("processes") instanceof Map<?,?> m ? m : Map.of();
                List<String> primary = toStringList(procs.get("primary"));
                Map<?,?> analysis = map.get("analysis") instanceof Map<?,?> m ? m : Map.of();
                List<String> allowed = new ArrayList<>(toStringList(analysis.get("engines")));
                allowed.addAll(toStringList(analysis.get("optional_engines")));
                if (appId == null || appId.isBlank()) continue;
                DesktopCatalogEntry entry = new DesktopCatalogEntry(
                    appId, display, category, mode, pkg, profileId, primary, List.copyOf(new LinkedHashSet<>(allowed))
                );
                byId.put(appId.toLowerCase(Locale.ROOT), entry);
                if (pkg != null && !pkg.isBlank()) {
                    byPkg.put(pkg.toLowerCase(Locale.ROOT), entry);
                }
            }
        } catch (IOException exc) {
            throw new IllegalStateException("Failed to read desktop target catalog: " + path, exc);
        }
        cachedById = Collections.unmodifiableMap(byId);
        cachedByPackage = Collections.unmodifiableMap(byPkg);
    }

    static DesktopCatalogEntry findByApplicationId(String appId) {
        if (appId == null || appId.isBlank()) return null;
        ensureLoaded();
        return cachedById.get(appId.trim().toLowerCase(Locale.ROOT));
    }

    static DesktopCatalogEntry findByPackageId(String packageId) {
        if (packageId == null || packageId.isBlank()) return null;
        ensureLoaded();
        return cachedByPackage.get(packageId.trim().toLowerCase(Locale.ROOT));
    }

    static Collection<DesktopCatalogEntry> allEntries() {
        ensureLoaded();
        return cachedById.values();
    }

    private static String str(Object value) {
        return value == null ? null : String.valueOf(value).trim();
    }

    private static List<String> toStringList(Object value) {
        if (!(value instanceof List<?> list)) return List.of();
        List<String> out = new ArrayList<>();
        for (Object item : list) {
            if (item != null && !String.valueOf(item).isBlank()) {
                out.add(String.valueOf(item).trim());
            }
        }
        return List.copyOf(out);
    }
}

final class DesktopTargetValidation {
    static final Set<String> ENGINE_IDS = Set.of(
        "winapp-cli", "pywinauto", "pefile", "sysinternals-procmon"
    );
    static final Pattern PROCESS_NAME = Pattern.compile("^[A-Za-z0-9_.+ -]{1,100}$");
    private static final Set<String> AUTHORIZATION_BASES = Set.of(
        "owner_or_developer", "written_permission", "local_training_lab",
        "lawful_possession_or_access", "other_documented_basis"
    );

    private DesktopTargetValidation() {}

    static DesktopCatalogEntry resolveCatalogEntry(DesktopTargetRequest request) {
        String appId = request.applicationId();
        String pkgId = request.packageId();
        if (appId != null && !appId.isBlank()) {
            DesktopCatalogEntry entry = DesktopCatalogLoader.findByApplicationId(appId);
            if (entry == null) {
                throw new IllegalArgumentException("Unsupported desktop applicationId: " + appId);
            }
            if (pkgId != null && !pkgId.isBlank() && entry.packageId() != null
                && !entry.packageId().equals(pkgId.trim())) {
                throw new IllegalArgumentException("packageId does not match the registered applicationId.");
            }
            if (pkgId != null && !pkgId.isBlank() && entry.packageId() == null) {
                throw new IllegalArgumentException("Preinstalled-only application does not accept an arbitrary packageId.");
            }
            return entry;
        }
        if (pkgId != null && !pkgId.isBlank()) {
            DesktopCatalogEntry entry = DesktopCatalogLoader.findByPackageId(pkgId);
            if (entry == null) {
                throw new IllegalArgumentException("Unsupported desktop package ID.");
            }
            return entry;
        }
        throw new IllegalArgumentException("Provide a registered applicationId or packageId.");
    }

    static DesktopTargetRequest validate(DesktopTargetRequest request, Instant now) {
        if (request == null || !Boolean.TRUE.equals(request.authorizationConfirmed())) {
            throw new IllegalArgumentException("Confirm that you own or are authorized to inspect this desktop application.");
        }
        String display = require(request.displayName(), "displayName", 200);
        DesktopCatalogEntry entry = resolveCatalogEntry(request);
        String basis = require(request.authorizationBasis(), "authorizationBasis", 64);
        if (!AUTHORIZATION_BASES.contains(basis)) throw new IllegalArgumentException("Unsupported authorization basis.");
        String reference = require(request.authorizationReference(), "authorizationReference", 2000);
        if (reference.length() < 10) throw new IllegalArgumentException("Authorization reference must contain at least 10 characters.");
        Instant expiry = request.authorizationExpiresAt();
        if (expiry == null || !expiry.isAfter(now) || expiry.isAfter(now.plus(Duration.ofDays(30)))) {
            throw new IllegalArgumentException("Authorization expiry must be in the future and no more than 30 days ahead.");
        }
        List<String> processes = request.processNames() == null || request.processNames().isEmpty()
            ? entry.primaryProcesses()
            : request.processNames().stream().map(v -> require(v, "processName", 100)).distinct().toList();
        if (processes.isEmpty() || processes.size() > 10 || processes.stream().anyMatch(
            v -> v.contains("..") || v.contains("/") || v.contains("\\") || !PROCESS_NAME.matcher(v).matches())) {
            throw new IllegalArgumentException("Provide 1-10 valid process names.");
        }
        String requestedMode = request.installationMode();
        String resolvedMode = entry.installationMode();
        if (requestedMode != null && !requestedMode.isBlank()) {
            if (!Set.of("winget_or_preinstalled", "preinstalled_only").contains(requestedMode)) {
                throw new IllegalArgumentException("Invalid installationMode.");
            }
            if ("winget_or_preinstalled".equals(requestedMode) && !entry.supportsWinget()) {
                throw new IllegalArgumentException("Application is preinstalled_only in the trusted registry.");
            }
            resolvedMode = requestedMode;
        }
        return new DesktopTargetRequest(
            display, entry.packageId(), processes, basis, reference, true, expiry,
            entry.applicationId(), resolvedMode
        );
    }

    static List<String> validateEngines(DesktopSessionRequest request) {
        List<String> selected = new ArrayList<>(request == null || request.engineIds() == null || request.engineIds().isEmpty()
            ? List.of("winapp-cli","pywinauto","pefile") : request.engineIds().stream().distinct().toList());
        if (selected.isEmpty() || selected.size() > 4 || !ENGINE_IDS.containsAll(selected)) {
            throw new IllegalArgumentException("Select one or more supported desktop engines.");
        }
        return selected;
    }

    private static String require(String value, String field, int max) {
        if (value == null || value.isBlank() || value.length() > max) {
            throw new IllegalArgumentException(field + " is required and must not exceed " + max + " characters.");
        }
        return value.trim();
    }
}

@Service
class DesktopAnalysisService {
    private final JdbcTemplate jdbc;
    private final StringRedisTemplate redis;
    private final ObjectMapper mapper;
    private final String queue;

    DesktopAnalysisService(JdbcTemplate jdbc, StringRedisTemplate redis, ObjectMapper mapper,
        @Value("$" + "{reverselens.desktop-queue:reverselens:desktop:jobs}") String queue) {
        this.jdbc = jdbc; this.redis = redis; this.mapper = mapper; this.queue = queue;
    }

    @Transactional
    DesktopTargetResponse register(DesktopTargetRequest request) throws JsonProcessingException {
        DesktopTargetRequest value = DesktopTargetValidation.validate(request, Instant.now());
        DesktopCatalogEntry entry = DesktopCatalogLoader.findByApplicationId(value.applicationId());
        UUID id = UUID.randomUUID(); Instant now = Instant.now();
        jdbc.update("""
            INSERT INTO desktop_targets(id,application_id,display_name,package_id,category,
              installation_mode,test_profile_id,process_names,authorization_basis,
              authorization_reference,authorization_confirmed,authorization_expires_at,status,created_at)
            VALUES(?,?,?,?,?,?,?,CAST(? AS jsonb),?,?,TRUE,?,'active',?)
            """, id, value.applicationId(), value.displayName(), value.packageId(),
            entry == null ? null : entry.category(), value.installationMode(),
            entry == null ? null : entry.testProfileId(),
            mapper.writeValueAsString(value.processNames()),
            value.authorizationBasis(), value.authorizationReference(),
            Timestamp.from(value.authorizationExpiresAt()), Timestamp.from(now));
        return new DesktopTargetResponse(id, value.applicationId(), value.displayName(), value.packageId(),
            entry == null ? null : entry.category(), value.installationMode(),
            entry == null ? null : entry.testProfileId(), value.processNames(),
            value.authorizationBasis(), value.authorizationExpiresAt(), "active", now);
    }

    List<DesktopTargetResponse> targets() {
        return jdbc.query("SELECT * FROM desktop_targets ORDER BY created_at DESC LIMIT 100",
            (rs,n) -> new DesktopTargetResponse(
                rs.getObject("id",UUID.class),
                rs.getString("application_id"),
                rs.getString("display_name"),
                rs.getString("package_id"),
                rs.getString("category"),
                rs.getString("installation_mode"),
                rs.getString("test_profile_id"),
                readStringList(rs.getString("process_names")),
                rs.getString("authorization_basis"),
                rs.getTimestamp("authorization_expires_at").toInstant(),
                rs.getString("status"),
                rs.getTimestamp("created_at").toInstant()));
    }

    @Transactional
    DesktopSessionResponse createSession(UUID targetId, DesktopSessionRequest request) throws JsonProcessingException {
        DesktopTargetResponse target = getTarget(targetId);
        if (target == null) throw new IllegalArgumentException("Desktop target not found.");
        if (!"active".equals(target.status()) || !target.authorizationExpiresAt().isAfter(Instant.now())) {
            throw new IllegalArgumentException("Desktop target authorization is disabled or expired.");
        }
        List<String> engines = DesktopTargetValidation.validateEngines(request);
        int duration = request == null || request.durationSeconds() == null ? 12 : request.durationSeconds();
        if (duration < 1 || duration > 180) throw new IllegalArgumentException("durationSeconds must be between 1 and 180.");
        boolean procmon = request != null && Boolean.TRUE.equals(request.captureProcmon());
        if (procmon && !engines.contains("sysinternals-procmon")) engines.add("sysinternals-procmon");
        if (!procmon && engines.contains("sysinternals-procmon")) {
            throw new IllegalArgumentException("Selecting sysinternals-procmon requires explicit captureProcmon=true.");
        }
        boolean preinstalledOnly = (request != null && Boolean.TRUE.equals(request.preinstalledOnly()))
            || "preinstalled_only".equals(target.installationMode())
            || target.packageId() == null;
        boolean install = !preinstalledOnly && (request == null || request.installIfMissing() == null || request.installIfMissing());
        boolean uninstall = !preinstalledOnly && (request == null || request.uninstallAfter() == null || request.uninstallAfter());
        UUID sessionId = UUID.randomUUID(); Instant now = Instant.now();
        jdbc.update("""
            INSERT INTO desktop_analysis_sessions(id,desktop_target_id,status,requested_engine_ids,
              duration_seconds,capture_procmon,install_if_missing,uninstall_after,preinstalled_only,created_at)
            VALUES(?,?,'queued',CAST(? AS jsonb),?,?,?,?,?,?)
            """, sessionId,targetId,mapper.writeValueAsString(engines),duration,procmon,install,uninstall,preinstalledOnly,Timestamp.from(now));
        for (String engine : engines) {
            jdbc.update("""
                INSERT INTO desktop_engine_executions(id,session_id,engine_id,status,manifest_json)
                VALUES(?,?,?,'queued','{}'::jsonb)
                """,UUID.randomUUID(),sessionId,engine);
        }
        Map<String,Object> job = new LinkedHashMap<>();
        job.put("sessionId",sessionId.toString());
        job.put("targetId",targetId.toString());
        job.put("applicationId",target.applicationId());
        job.put("displayName",target.displayName());
        job.put("packageId",target.packageId());
        job.put("installationMode",target.installationMode());
        job.put("processNames",target.processNames());
        job.put("engineIds",engines);
        job.put("durationSeconds",duration);
        job.put("captureProcmon",procmon);
        job.put("installIfMissing",install);
        job.put("uninstallAfter",uninstall);
        job.put("preinstalledOnly",preinstalledOnly);
        job.put("authorizationExpiresAt",target.authorizationExpiresAt().toString());
        String encoded = mapper.writeValueAsString(job);
        Runnable enqueue = () -> redis.opsForList().leftPush(queue,encoded);
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override public void afterCommit() { enqueue.run(); }
            });
        } else enqueue.run();
        return getSession(sessionId);
    }

    DesktopTargetResponse getTarget(UUID id) {
        List<DesktopTargetResponse> rows = jdbc.query("SELECT * FROM desktop_targets WHERE id=?",
            (rs,n) -> new DesktopTargetResponse(
                rs.getObject("id",UUID.class),
                rs.getString("application_id"),
                rs.getString("display_name"),
                rs.getString("package_id"),
                rs.getString("category"),
                rs.getString("installation_mode"),
                rs.getString("test_profile_id"),
                readStringList(rs.getString("process_names")),
                rs.getString("authorization_basis"),
                rs.getTimestamp("authorization_expires_at").toInstant(),
                rs.getString("status"),
                rs.getTimestamp("created_at").toInstant()),id);
        return rows.stream().findFirst().orElse(null);
    }

    DesktopSessionResponse getSession(UUID id) {
        List<DesktopSessionResponse> rows = jdbc.query("SELECT * FROM desktop_analysis_sessions WHERE id=?",
            (rs,n) -> new DesktopSessionResponse(rs.getObject("id",UUID.class),
                rs.getObject("desktop_target_id",UUID.class),rs.getString("status"),
                readStringList(rs.getString("requested_engine_ids")),rs.getInt("duration_seconds"),
                rs.getBoolean("capture_procmon"),rs.getBoolean("install_if_missing"),
                rs.getBoolean("uninstall_after"),rs.getBoolean("preinstalled_only"),
                rs.getString("host_label"),
                readMap(rs.getString("manifest_json")),rs.getString("error_summary"),
                rs.getTimestamp("created_at").toInstant(),
                rs.getTimestamp("started_at")==null?null:rs.getTimestamp("started_at").toInstant(),
                rs.getTimestamp("finished_at")==null?null:rs.getTimestamp("finished_at").toInstant()),id);
        return rows.stream().findFirst().orElse(null);
    }

    String nextJob(int waitSeconds) {
        int wait = Math.max(0,Math.min(waitSeconds,10));
        return wait == 0 ? redis.opsForList().rightPop(queue)
            : redis.opsForList().rightPop(queue,Duration.ofSeconds(wait));
    }

    @Transactional
    void updateSession(UUID id, DesktopWorkerUpdate update) throws JsonProcessingException {
        if (update == null || !Set.of("running","succeeded","partial","failed","cancelled").contains(update.status())) {
            throw new IllegalArgumentException("Invalid desktop session status.");
        }
        DesktopSessionResponse current = getSession(id);
        if (current == null) throw new IllegalArgumentException("Desktop session not found.");
        Map<String,Object> manifest = update.manifest() == null ? Map.of() : update.manifest();
        int changed = jdbc.update("""
            UPDATE desktop_analysis_sessions SET status=?,host_label=COALESCE(?,host_label),
              manifest_json=CAST(? AS jsonb),error_summary=?,
              started_at=CASE WHEN ?='running' THEN COALESCE(started_at,NOW()) ELSE started_at END,
              finished_at=CASE WHEN ? IN ('succeeded','partial','failed','cancelled') THEN NOW() ELSE finished_at END
            WHERE id=? AND status IN ('queued','running')
            """,update.status(),truncate(update.hostLabel()),mapper.writeValueAsString(manifest),
            truncate(update.errorSummary()),update.status(),update.status(),id);
        if (changed == 0) throw new IllegalArgumentException("Desktop session is already terminal.");
        Object value = manifest.get("engine_results");
        if (value instanceof Map<?,?> engineResults) {
            for (String engine : current.engineIds()) {
                Object engineValue = engineResults.get(engine);
                Map<String,Object> detail = engineValue instanceof Map<?,?> map ? castMap(map) : Map.of();
                String engineStatus = String.valueOf(detail.getOrDefault("status","not_requested"));
                if (!Set.of("succeeded","partial","failed","unavailable","unsupported_platform","not_requested").contains(engineStatus)) {
                    engineStatus = "partial";
                }
                jdbc.update("""
                    UPDATE desktop_engine_executions SET status=?,manifest_json=CAST(? AS jsonb),
                      started_at=COALESCE(started_at,NOW()),finished_at=NOW(),error_summary=?
                    WHERE session_id=? AND engine_id=?
                    """,engineStatus,mapper.writeValueAsString(detail),
                    truncate(String.valueOf(detail.getOrDefault("error",""))),id,engine);
            }
        }
        Object evidenceValue = manifest.get("evidence");
        if (evidenceValue instanceof List<?> evidenceList) {
            for (Object rawEvidence : evidenceList) {
                if (!(rawEvidence instanceof Map<?,?> rawMap)) continue;
                Map<String,Object> item = castMap(rawMap);
                String engineId = String.valueOf(item.getOrDefault("engine_id",""));
                String artifactName = String.valueOf(item.getOrDefault("artifact_name",""));
                String hash = String.valueOf(item.getOrDefault("sha256",""));
                Object sizeValue = item.get("size_bytes");
                long size = sizeValue instanceof Number number ? number.longValue() : -1L;
                String evidenceType = String.valueOf(item.getOrDefault("evidence_type","file"));
                String localPath = String.valueOf(item.getOrDefault("host_local_path",""));
                if (!current.engineIds().contains(engineId) || artifactName.isBlank() || artifactName.length() > 512
                    || artifactName.startsWith("/") || artifactName.contains("\\")
                    || Arrays.asList(artifactName.split("/")).contains("..")
                    || !hash.matches("(?i)^[a-f0-9]{64}$") || size < 0
                    || evidenceType.length() > 64 || localPath.length() > 2048) {
                    throw new IllegalArgumentException("Desktop worker submitted invalid evidence metadata.");
                }
                jdbc.update("""
                    INSERT INTO desktop_evidence(id,session_id,engine_id,evidence_type,artifact_name,
                      artifact_sha256,size_bytes,host_local_path,metadata_json)
                    VALUES(?,?,?,?,?,?,?,?,CAST(? AS jsonb))
                    ON CONFLICT(session_id,engine_id,artifact_name) DO NOTHING
                    """,UUID.randomUUID(),id,engineId,evidenceType,artifactName,hash,size,
                    localPath,mapper.writeValueAsString(item));
            }
        }
    }

    private static String truncate(String value) {
        return value == null ? null : value.substring(0,Math.min(4000,value.length()));
    }
    private static List<String> readStringList(String json) {
        try { return new ObjectMapper().readValue(json,new TypeReference<List<String>>(){}); }
        catch (Exception e) { return List.of(); }
    }
    private static Map<String,Object> readMap(String json) {
        try { return new ObjectMapper().readValue(json,new TypeReference<Map<String,Object>>(){}); }
        catch (Exception e) { return Map.of(); }
    }
    @SuppressWarnings("unchecked")
    private static Map<String,Object> castMap(Map<?,?> input) {
        Map<String,Object> out = new LinkedHashMap<>();
        for (Map.Entry<?,?> e : input.entrySet()) out.put(String.valueOf(e.getKey()),e.getValue());
        return out;
    }
}

@RestController
@RequestMapping("/api/v1/desktop")
class DesktopController {
    private final DesktopAnalysisService service;
    DesktopController(DesktopAnalysisService service) { this.service = service; }

    @GetMapping("/catalog")
    Collection<DesktopCatalogEntry> catalog() { return DesktopCatalogLoader.allEntries(); }

    @PostMapping("/targets")
    @ResponseStatus(HttpStatus.CREATED)
    DesktopTargetResponse register(@RequestBody DesktopTargetRequest request) throws JsonProcessingException {
        return service.register(request);
    }

    @GetMapping("/targets")
    List<DesktopTargetResponse> targets() { return service.targets(); }

    @PostMapping("/targets/{id}/sessions")
    @ResponseStatus(HttpStatus.CREATED)
    DesktopSessionResponse create(@PathVariable UUID id,@RequestBody(required=false) DesktopSessionRequest request)
        throws JsonProcessingException { return service.createSession(id,request); }

    @GetMapping("/sessions/{id}")
    DesktopSessionResponse get(@PathVariable UUID id) {
        DesktopSessionResponse result = service.getSession(id);
        if (result == null) throw new IllegalArgumentException("Desktop session not found.");
        return result;
    }
}

@RestController
@RequestMapping("/internal/v1/desktop")
class DesktopWorkerController {
    private final DesktopAnalysisService service;
    private final String token;
    DesktopWorkerController(DesktopAnalysisService service,
        @Value("$" + "{reverselens.worker-token}") String token) {
        this.service = service; this.token = token;
    }

    @GetMapping("/jobs/next")
    ResponseEntity<String> next(@RequestHeader("X-ReverseLens-Worker-Token") String supplied,
        @RequestParam(defaultValue="5") int waitSeconds) {
        verify(supplied);
        String job = service.nextJob(waitSeconds);
        return job == null ? ResponseEntity.noContent().build() : ResponseEntity.ok(job);
    }

    @PutMapping("/sessions/{id}")
    ResponseEntity<Void> update(@PathVariable UUID id,
        @RequestHeader("X-ReverseLens-Worker-Token") String supplied,
        @RequestBody DesktopWorkerUpdate update) throws JsonProcessingException {
        verify(supplied);
        service.updateSession(id,update);
        return ResponseEntity.noContent().build();
    }

    private void verify(String supplied) {
        if (supplied == null || !MessageDigest.isEqual(token.getBytes(StandardCharsets.UTF_8),supplied.getBytes(StandardCharsets.UTF_8))) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED,"Desktop worker token rejected");
        }
    }
}
