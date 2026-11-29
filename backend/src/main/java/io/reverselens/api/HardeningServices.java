package io.reverselens.api;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.sql.Timestamp;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.UUID;

@Component
class QuotaService {
    private final JdbcTemplate jdbc;
    private final long maxStoredUploadBytes;
    private final int maxActiveExecutions;
    private final int maxActivePerTarget;
    private final int maxEnginesPerRun;
    private final int maxActiveWebCapturesPerTarget;

    QuotaService(
        JdbcTemplate jdbc,
        @Value("${reverselens.quotas.max-stored-upload-bytes:21474836480}") long maxStoredUploadBytes,
        @Value("${reverselens.quotas.max-active-executions:16}") int maxActiveExecutions,
        @Value("${reverselens.quotas.max-active-per-target:12}") int maxActivePerTarget,
        @Value("${reverselens.quotas.max-engines-per-run:12}") int maxEnginesPerRun,
        @Value("${reverselens.quotas.max-active-web-captures-per-target:2}") int maxActiveWebCapturesPerTarget
    ) {
        this.jdbc = jdbc;
        this.maxStoredUploadBytes = maxStoredUploadBytes;
        this.maxActiveExecutions = maxActiveExecutions;
        this.maxActivePerTarget = maxActivePerTarget;
        this.maxEnginesPerRun = maxEnginesPerRun;
        this.maxActiveWebCapturesPerTarget = maxActiveWebCapturesPerTarget;
    }

    @Transactional(propagation = Propagation.MANDATORY)
    void assertUploadCapacity(long incomingBytes) {
        if (incomingBytes <= 0 || incomingBytes > maxStoredUploadBytes) {
            throw new IllegalArgumentException("Upload does not fit the configured workspace storage quota.");
        }
        lockQuotaAdmission();
        Long stored = jdbc.queryForObject("SELECT COALESCE(SUM(size_bytes),0) FROM targets", Long.class);
        if (stored == null || incomingBytes > maxStoredUploadBytes - stored) {
            throw new IllegalArgumentException("Workspace upload quota reached; delete old targets or increase the configured quota.");
        }
    }

    @Transactional(propagation = Propagation.MANDATORY)
    void assertCanQueueAnalysis(UUID targetId, int requestedEngines) {
        if (requestedEngines < 1 || requestedEngines > maxEnginesPerRun) {
            throw new IllegalArgumentException("A run may select between 1 and " + maxEnginesPerRun + " engines.");
        }
        lockQuotaAdmission();
        long active = activeExecutions() + activeCaptures();
        if (active + requestedEngines > maxActiveExecutions) {
            throw new IllegalArgumentException("Global execution quota reached; wait for queued/running jobs to finish.");
        }
        Long targetActive = jdbc.queryForObject("""
            SELECT COUNT(*) FROM engine_executions e
            JOIN analysis_runs r ON r.id=e.run_id
            WHERE r.target_id=? AND e.status IN ('queued','running')
            """, Long.class, targetId);
        if ((targetActive == null ? 0 : targetActive) + requestedEngines > maxActivePerTarget) {
            throw new IllegalArgumentException("Per-target execution quota reached.");
        }
    }

    @Transactional(propagation = Propagation.MANDATORY)
    void assertCanQueueWebCapture(UUID targetId) {
        lockQuotaAdmission();
        if (activeExecutions() + activeCaptures() + 1 > maxActiveExecutions) {
            throw new IllegalArgumentException("Global execution quota reached; wait for queued/running jobs to finish.");
        }
        Long targetActive = jdbc.queryForObject("""
            SELECT COUNT(*) FROM web_capture_runs
            WHERE web_target_id=? AND status IN ('queued','running','cancel_requested')
            """, Long.class, targetId);
        if ((targetActive == null ? 0 : targetActive) >= maxActiveWebCapturesPerTarget) {
            throw new IllegalArgumentException("Per-web-target capture quota reached.");
        }
    }

    private void lockQuotaAdmission() {
        int updated = jdbc.update("UPDATE phase6_quota_lock SET touched_at=NOW() WHERE singleton_id=1");
        if (updated != 1) throw new IllegalStateException("Phase 6 quota lock is not initialized.");
    }

    private long activeExecutions() {
        Long count = jdbc.queryForObject(
            "SELECT COUNT(*) FROM engine_executions WHERE status IN ('queued','running')", Long.class);
        return count == null ? 0 : count;
    }

    private long activeCaptures() {
        Long count = jdbc.queryForObject(
            "SELECT COUNT(*) FROM web_capture_runs WHERE status IN ('queued','running','cancel_requested')", Long.class);
        return count == null ? 0 : count;
    }
}

@Configuration(proxyBeanMethods = false)
@EnableScheduling
class HardeningSchedulingConfiguration {}

@Component
class RetentionService {
    private static final Logger log = LoggerFactory.getLogger(RetentionService.class);
    private final JdbcTemplate jdbc;
    private final WorkspaceService workspace;
    private final boolean enabled;
    private final int retentionDays;
    private final int batchSize;

    RetentionService(
        JdbcTemplate jdbc,
        WorkspaceService workspace,
        @Value("${reverselens.retention.enabled:false}") boolean enabled,
        @Value("${reverselens.retention.days:30}") int retentionDays,
        @Value("${reverselens.retention.batch-size:100}") int batchSize
    ) {
        this.jdbc = jdbc;
        this.workspace = workspace;
        this.enabled = enabled;
        this.retentionDays = Math.max(1, Math.min(retentionDays, 3650));
        this.batchSize = Math.max(1, Math.min(batchSize, 1000));
    }

    @Scheduled(fixedDelayString = "${reverselens.retention.sweep-ms:21600000}")
    void purgeExpiredTerminalRuns() {
        if (!enabled) return;
        Instant cutoff = Instant.now().minus(retentionDays, ChronoUnit.DAYS);
        purgeAndroidRuns(cutoff);
        purgeWebCaptures(cutoff);
    }

    private void purgeAndroidRuns(Instant cutoff) {
        List<ExpiredWorkspace> rows = jdbc.query("""
            SELECT id, workspace_path FROM analysis_runs
            WHERE status IN ('succeeded','partial','failed','timed_out','cancelled','incompatible')
              AND finished_at IS NOT NULL AND finished_at<?
            ORDER BY finished_at LIMIT ?
            """, (rs, row) -> new ExpiredWorkspace(rs.getObject("id", UUID.class), rs.getString("workspace_path")),
            Timestamp.from(cutoff), batchSize);
        for (ExpiredWorkspace item : rows) {
            try {
                workspace.delete(item.workspacePath());
                jdbc.update("DELETE FROM analysis_runs WHERE id=? AND status IN ('succeeded','partial','failed','timed_out','cancelled','incompatible')",
                    item.id());
            } catch (Exception exc) {
                log.warn("Retention could not purge analysis run {}: {}", item.id(), exc.getClass().getSimpleName());
            }
        }
    }

    private void purgeWebCaptures(Instant cutoff) {
        List<ExpiredWorkspace> rows = jdbc.query("""
            SELECT id, workspace_path FROM web_capture_runs
            WHERE status IN ('succeeded','partial','failed','cancelled')
              AND finished_at IS NOT NULL AND finished_at<?
            ORDER BY finished_at LIMIT ?
            """, (rs, row) -> new ExpiredWorkspace(rs.getObject("id", UUID.class), rs.getString("workspace_path")),
            Timestamp.from(cutoff), batchSize);
        for (ExpiredWorkspace item : rows) {
            try {
                workspace.delete(item.workspacePath());
                jdbc.update("DELETE FROM web_capture_runs WHERE id=? AND status IN ('succeeded','partial','failed','cancelled')", item.id());
            } catch (Exception exc) {
                log.warn("Retention could not purge web capture {}: {}", item.id(), exc.getClass().getSimpleName());
            }
        }
    }

    private record ExpiredWorkspace(UUID id, String workspacePath) {}
}
