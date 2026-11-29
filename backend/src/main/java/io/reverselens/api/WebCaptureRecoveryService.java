package io.reverselens.api;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.io.IOException;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

/**
 * Recovers web captures whose browser worker stopped heartbeating.
 *
 * The timeout is intentionally longer than the maximum browser capture plus
 * the bounded offline-analyzer budgets. It is a crash/outage recovery backstop,
 * not the normal user cancellation path.
 */
@Component
class WebCaptureRecoveryService {
    private static final Logger log = LoggerFactory.getLogger(WebCaptureRecoveryService.class);

    private final JdbcTemplate jdbc;
    private final WorkspaceService workspace;
    private final int staleAfterSeconds;
    private final int batchSize;

    WebCaptureRecoveryService(
        JdbcTemplate jdbc,
        WorkspaceService workspace,
        @Value("${reverselens.web-capture.recovery-timeout-seconds:900}") int staleAfterSeconds,
        @Value("${reverselens.web-capture.recovery-batch-size:100}") int batchSize
    ) {
        this.jdbc = jdbc;
        this.workspace = workspace;
        this.staleAfterSeconds = Math.max(120, Math.min(staleAfterSeconds, 3600));
        this.batchSize = Math.max(1, Math.min(batchSize, 500));
    }

    @Scheduled(fixedDelayString = "${reverselens.web-capture.recovery-sweep-ms:60000}")
    @Transactional
    public void recoverStaleCaptures() {
        Instant cutoff = Instant.now().minusSeconds(staleAfterSeconds);
        List<StaleCapture> stale = jdbc.query("""
            SELECT id, workspace_path, status
            FROM web_capture_runs
            WHERE status IN ('queued','running','cancel_requested')
              AND COALESCE(heartbeat_at,started_at,created_at) < ?
            ORDER BY COALESCE(heartbeat_at,started_at,created_at)
            LIMIT ?
            FOR UPDATE SKIP LOCKED
            """,
            (rs, row) -> new StaleCapture(
                rs.getObject("id", UUID.class),
                rs.getString("workspace_path"),
                rs.getString("status")
            ),
            Timestamp.from(cutoff), batchSize
        );

        for (StaleCapture capture : stale) {
            boolean cancellationWasPending = "cancel_requested".equals(capture.status());
            String terminalStatus = WebCaptureLifecycle.recoveryTransition(capture.status());
            String reason = cancellationWasPending
                ? "Browser worker heartbeat expired while cancellation was pending; run was marked cancelled."
                : "queued".equals(capture.status())
                    ? "Queued capture was not delivered to a worker before its recovery deadline; run was marked failed."
                    : "Browser worker heartbeat expired; run was marked failed.";
            int changed = jdbc.update("""
                UPDATE web_capture_runs
                SET status=?, finished_at=NOW(), heartbeat_at=NOW(), error_summary=?
                WHERE id=? AND status=?
                """, terminalStatus, reason, capture.id(), capture.status());
            if (changed != 1) continue;

            log.warn("Recovered stale web capture {} from {} to {}",
                capture.id(), capture.status(), terminalStatus);
            Runnable cleanup = () -> {
                try {
                    workspace.delete(capture.workspacePath());
                } catch (IOException | RuntimeException exc) {
                    log.warn("Stale web capture workspace cleanup failed for {}: {}",
                        capture.id(), exc.getClass().getSimpleName());
                }
            };
            if (TransactionSynchronizationManager.isSynchronizationActive()) {
                TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                    @Override public void afterCommit() { cleanup.run(); }
                });
            } else {
                cleanup.run();
            }
        }
    }

    private record StaleCapture(UUID id, String workspacePath, String status) {}
}
