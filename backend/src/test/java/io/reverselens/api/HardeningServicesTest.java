package io.reverselens.api;

import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class HardeningServicesTest {
    @Test
    void rejectsRunWhenSelectedEngineCountExceedsConfiguredLimitBeforeDbAdmission() {
        JdbcTemplate jdbc = mock(JdbcTemplate.class);
        QuotaService quotas = new QuotaService(jdbc, 1024, 4, 3, 2, 1);

        assertThatThrownBy(() -> quotas.assertCanQueueAnalysis(UUID.randomUUID(), 3))
            .isInstanceOf(IllegalArgumentException.class)
            .hasMessageContaining("between 1 and 2");
        verifyNoInteractions(jdbc);
    }

    @Test
    void rejectsUploadLargerThanConfiguredAggregateStorageQuota() {
        JdbcTemplate jdbc = mock(JdbcTemplate.class);
        QuotaService quotas = new QuotaService(jdbc, 100, 4, 3, 2, 1);

        assertThatThrownBy(() -> quotas.assertUploadCapacity(101))
            .isInstanceOf(IllegalArgumentException.class)
            .hasMessageContaining("storage quota");
        verifyNoInteractions(jdbc);
    }

    @Test
    void rejectsPerTargetCaptureOverflow() {
        JdbcTemplate jdbc = mock(JdbcTemplate.class);
        UUID target = UUID.randomUUID();
        QuotaService quotas = new QuotaService(jdbc, 1024, 4, 3, 2, 1);
        when(jdbc.update("UPDATE phase6_quota_lock SET touched_at=NOW() WHERE singleton_id=1")).thenReturn(1);
        when(jdbc.queryForObject("SELECT COUNT(*) FROM engine_executions WHERE status IN ('queued','running')", Long.class)).thenReturn(0L);
        when(jdbc.queryForObject("SELECT COUNT(*) FROM web_capture_runs WHERE status IN ('queued','running')", Long.class)).thenReturn(0L);
        when(jdbc.queryForObject(
            "SELECT COUNT(*) FROM web_capture_runs WHERE web_target_id=? AND status IN ('queued','running')",
            Long.class, target)).thenReturn(1L);

        assertThatThrownBy(() -> quotas.assertCanQueueWebCapture(target))
            .isInstanceOf(IllegalArgumentException.class)
            .hasMessageContaining("Per-web-target capture quota");
    }

    @Test
    void workspaceDeletionRefusesToTraverseSymlinkedParent() throws Exception {
        Path root = Path.of(System.getProperty("java.io.tmpdir")).resolve("reverselens-hardening-" + UUID.randomUUID());
        WorkspaceService workspace = new WorkspaceService(root.toString());
        Path outside = root.resolveSibling(root.getFileName() + "-outside");
        Files.createDirectories(outside);
        Path marker = outside.resolve("keep.txt");
        Files.writeString(marker, "preserve");
        Files.createSymbolicLink(root.resolve("link"), outside);

        try {
            org.assertj.core.api.Assertions.assertThatThrownBy(() -> workspace.delete("link/keep.txt"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("symbolic link");
            org.assertj.core.api.Assertions.assertThat(Files.readString(marker)).isEqualTo("preserve");
        } finally {
            workspace.delete("link");
            Files.deleteIfExists(marker);
            Files.deleteIfExists(outside);
            Files.deleteIfExists(root);
        }
    }

    @Test
    void retentionIsDisabledByDefaultAndDoesNotQueryDatabase() {
        JdbcTemplate jdbc = mock(JdbcTemplate.class);
        WorkspaceService workspace;
        try {
            workspace = new WorkspaceService(Path.of(System.getProperty("java.io.tmpdir"),
                "reverselens-retention-" + UUID.randomUUID()).toString());
        } catch (Exception exc) {
            throw new AssertionError(exc);
        }
        RetentionService retention = new RetentionService(jdbc, workspace, false, 30, 100);

        retention.purgeExpiredTerminalRuns();

        verifyNoInteractions(jdbc);
    }
}
