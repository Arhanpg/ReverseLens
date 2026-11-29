package io.reverselens.api;

import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/api/v1/runs/{runId}")
class DossierController {
    private final DossierService dossier;

    DossierController(DossierService dossier) {
        this.dossier = dossier;
    }

    @GetMapping("/dossier")
    DossierSummary summary(@PathVariable UUID runId) throws IOException {
        return dossier.summary(runId);
    }

    @GetMapping("/preview")
    DossierPreview preview(@PathVariable UUID runId,
                           @RequestParam String path,
                           @RequestParam(defaultValue = "false") boolean revealSecrets) throws IOException {
        return dossier.preview(runId, path, revealSecrets);
    }

    @GetMapping("/observations")
    List<DossierObservation> observations(@PathVariable UUID runId,
                                          @RequestParam(required = false) String query,
                                          @RequestParam(required = false) String engineId,
                                          @RequestParam(required = false) String confidence,
                                          @RequestParam(defaultValue = "500") int limit) throws IOException {
        return dossier.observations(runId, query, engineId, confidence, limit);
    }

    @GetMapping("/graphs")
    List<DossierGraphInfo> graphs(@PathVariable UUID runId) throws IOException {
        return dossier.graphs(runId);
    }

    @GetMapping("/graph")
    DossierGraph graph(@PathVariable UUID runId, @RequestParam String path) throws IOException {
        return dossier.graph(runId, path);
    }

    @GetMapping("/search")
    List<DossierSearchHit> search(@PathVariable UUID runId,
                                  @RequestParam("q") String query,
                                  @RequestParam(required = false) String engineId,
                                  @RequestParam(defaultValue = "false") boolean revealSecrets,
                                  @RequestParam(defaultValue = "50") int limit) throws IOException {
        return dossier.search(runId, query, engineId, revealSecrets, limit);
    }

    @GetMapping("/comparison-options")
    List<DossierRunOption> comparisonOptions(@PathVariable UUID runId) {
        return dossier.comparisonOptions(runId);
    }

    @GetMapping("/compare")
    Map<String,Object> compare(@PathVariable UUID runId, @RequestParam UUID against) throws IOException {
        return dossier.compare(runId, against);
    }

    @GetMapping("/annotations")
    List<DossierAnnotation> annotations(@PathVariable UUID runId) {
        return dossier.annotations(runId);
    }

    @PostMapping("/annotations")
    ResponseEntity<DossierAnnotation> createAnnotation(@PathVariable UUID runId,
                                                        @RequestBody DossierAnnotationRequest request) throws IOException {
        return ResponseEntity.status(201).body(dossier.createAnnotation(runId, request));
    }

    @PutMapping("/annotations/{annotationId}")
    DossierAnnotation updateAnnotation(@PathVariable UUID runId, @PathVariable UUID annotationId,
                                       @RequestBody DossierAnnotationRequest request) throws IOException {
        return dossier.updateAnnotation(runId, annotationId, request);
    }

    @DeleteMapping("/annotations/{annotationId}")
    ResponseEntity<Void> deleteAnnotation(@PathVariable UUID runId, @PathVariable UUID annotationId) {
        dossier.deleteAnnotation(runId, annotationId);
        return ResponseEntity.noContent().build();
    }

    @GetMapping(value = "/report", params = "format=json", produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<Map<String,Object>> reportJson(@PathVariable UUID runId) throws IOException {
        return ResponseEntity.ok()
            .header(HttpHeaders.CONTENT_DISPOSITION, attachment("reverselens-dossier-" + runId + ".json"))
            .body(dossier.reportJson(runId));
    }

    @GetMapping(value = "/report", params = "format=markdown", produces = "text/markdown")
    ResponseEntity<String> reportMarkdown(@PathVariable UUID runId) throws IOException {
        return ResponseEntity.ok()
            .contentType(MediaType.parseMediaType("text/markdown; charset=UTF-8"))
            .header(HttpHeaders.CONTENT_DISPOSITION, attachment("reverselens-dossier-" + runId + ".md"))
            .body(dossier.reportMarkdown(runId));
    }

    @GetMapping(value = "/report", params = "format=sarif", produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<Map<String,Object>> reportSarif(@PathVariable UUID runId) {
        return ResponseEntity.ok()
            .header(HttpHeaders.CONTENT_DISPOSITION, attachment("reverselens-dossier-" + runId + ".sarif"))
            .body(dossier.reportSarif(runId));
    }

    private static String attachment(String filename) {
        return ContentDisposition.attachment().filename(filename, StandardCharsets.UTF_8).build().toString();
    }
}
