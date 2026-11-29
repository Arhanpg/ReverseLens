package io.reverselens.api;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.jdbc.core.JdbcTemplate;

import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

class DossierServiceTest {
    @TempDir Path temp;

    private RunResponse run(UUID runId, UUID targetId) {
        return new RunResponse(runId, targetId, "succeeded", List.of("ghidra"),
            "a".repeat(64), Instant.now(), Instant.now(), Instant.now(), List.of());
    }

    @Test
    void previewDefaultsToSecretMaskingAndPreservesTheOriginalHash() throws Exception {
        UUID runId = UUID.randomUUID();
        UUID targetId = UUID.randomUUID();
        Path source = temp.resolve("Main.java");
        String raw = "class Main { String token = \"ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789\"; }";
        Files.writeString(source, raw);

        RunService runs = mock(RunService.class);
        when(runs.get(runId)).thenReturn(run(runId, targetId));
        when(runs.file(runId, "engines/ghidra/raw/Main.java")).thenReturn(source);

        DossierService service = new DossierService(mock(JdbcTemplate.class), new ObjectMapper(), runs);
        DossierPreview preview = service.preview(runId, "engines/ghidra/raw/Main.java", false);

        assertThat(preview.secretsMasked()).isTrue();
        assertThat(preview.content()).contains("[REDACTED_CANDIDATE]");
        assertThat(preview.content()).doesNotContain("ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ");
        assertThat(preview.sha256()).hasSize(64);
        assertThat(preview.language()).isEqualTo("java");
    }

    @Test
    void explicitSecretRevealIsScopedToTheRequestedPreview() throws Exception {
        UUID runId = UUID.randomUUID();
        UUID targetId = UUID.randomUUID();
        Path source = temp.resolve("config.json");
        String raw = "{\"api_key\":\"superSecretValue12345\"}";
        Files.writeString(source, raw);

        RunService runs = mock(RunService.class);
        when(runs.get(runId)).thenReturn(run(runId, targetId));
        when(runs.file(runId, "engines/ghidra/raw/config.json")).thenReturn(source);

        DossierService service = new DossierService(mock(JdbcTemplate.class), new ObjectMapper(), runs);
        DossierPreview masked = service.preview(runId, "engines/ghidra/raw/config.json", false);
        DossierPreview revealed = service.preview(runId, "engines/ghidra/raw/config.json", true);

        assertThat(masked.content()).contains("[REDACTED_CANDIDATE]");
        assertThat(revealed.content()).contains("superSecretValue12345");
        assertThat(revealed.secretsMasked()).isFalse();
        assertThat(masked.sha256()).isEqualTo(revealed.sha256());
    }

    @Test
    void graphEdgesAreReturnedOnlyWhenTheirEvidenceHashMatches() throws Exception {
        UUID runId = UUID.randomUUID();
        UUID targetId = UUID.randomUUID();
        Path graphPath = temp.resolve("call-graph.json");
        Path evidencePath = temp.resolve("native.json");
        Files.writeString(evidencePath, "{\"function\":\"JNI_OnLoad\"}");
        byte[] evidenceDigest = java.security.MessageDigest.getInstance("SHA-256").digest(Files.readAllBytes(evidencePath));
        String evidenceSha = java.util.HexFormat.of().formatHex(evidenceDigest);
        String graph = """
            {
              "graph_type":"native_call_graph",
              "nodes":[{"id":"1000","name":"JNI_OnLoad"},{"id":"2000","name":"native_init"}],
              "edges":[
                {"id":"edge-valid","caller":"1000","callee":"2000","evidence_path":"raw/native.json","evidence_sha256":"%s","validation_status":"static_reference"},
                {"id":"edge-stale","caller":"1000","callee":"3000","evidence_path":"raw/native.json","evidence_sha256":"%s","validation_status":"static_reference"}
              ],
              "limitations":["Static call references are not runtime traces."]
            }
            """.formatted(evidenceSha, "0".repeat(64));
        Files.writeString(graphPath, graph);

        RunService runs = mock(RunService.class);
        when(runs.get(runId)).thenReturn(run(runId, targetId));
        when(runs.file(runId, "engines/ghidra/graphs/call-graph.json")).thenReturn(graphPath);
        when(runs.file(runId, "engines/ghidra/raw/native.json")).thenReturn(evidencePath);

        DossierService service = new DossierService(mock(JdbcTemplate.class), new ObjectMapper(), runs);
        DossierGraph result = service.graph(runId, "engines/ghidra/graphs/call-graph.json");

        assertThat(result.nodes()).hasSize(2);
        assertThat(result.edges()).hasSize(1);
        assertThat(result.edges().get(0).id()).isEqualTo("edge-valid");
        assertThat(result.edges().get(0).validationStatus()).isEqualTo("static_reference");
        assertThat(result.limitations()).contains("Static call references are not runtime traces.");
    }

    @Test
    void confirmedFindingRequiresEvidenceBasedAnalystReview() {
        assertThat(DossierService.sarifLevel("critical")).isEqualTo("error");
        assertThat(DossierService.sarifLevel("high")).isEqualTo("error");
        assertThat(DossierService.sarifLevel("medium")).isEqualTo("warning");
        assertThat(DossierService.sarifLevel("not_assessed")).isEqualTo("none");
        assertThat(DossierService.redactSecrets("api_key=superSecretValue12345"))
            .contains("[REDACTED_CANDIDATE]");
    }
}


    @Test
    void comparisonsRejectDifferentTargetsBeforeReadingArtifacts() throws Exception {
        UUID leftId = UUID.randomUUID(), rightId = UUID.randomUUID();
        UUID leftTarget = UUID.randomUUID(), rightTarget = UUID.randomUUID();
        RunService runs = mock(RunService.class);
        when(runs.get(leftId)).thenReturn(run(leftId, leftTarget));
        when(runs.get(rightId)).thenReturn(run(rightId, rightTarget));
        DossierService service = new DossierService(mock(JdbcTemplate.class), new ObjectMapper(), runs);

        org.assertj.core.api.Assertions.assertThatThrownBy(() -> service.compare(leftId, rightId))
            .isInstanceOf(IllegalArgumentException.class)
            .hasMessageContaining("same target");
        verify(runs, never()).files(any());
    }

    @Test
    void annotationEngineMustBelongToTheRun() throws Exception {
        UUID runId = UUID.randomUUID(), targetId = UUID.randomUUID();
        RunService runs = mock(RunService.class);
        when(runs.get(runId)).thenReturn(run(runId, targetId));
        DossierService service = new DossierService(mock(JdbcTemplate.class), new ObjectMapper(), runs);
        DossierAnnotationRequest request = new DossierAnnotationRequest(
            "jadx", "engines/jadx/raw/source.java", "b".repeat(64),
            "observation", "not_assessed", "Candidate observation", "",
            "unknown", "unreviewed", ""
        );

        org.assertj.core.api.Assertions.assertThatThrownBy(() -> service.createAnnotation(runId, request))
            .isInstanceOf(IllegalArgumentException.class)
            .hasMessageContaining("not part of this run");
    }
