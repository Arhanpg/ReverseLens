package io.reverselens.api;

import org.junit.jupiter.api.Test;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

class DesktopTargetValidationTest {
    private DesktopTargetRequest request(String packageId, List<String> processNames,
        boolean confirmed, Instant expiry) {
        return new DesktopTargetRequest(
            "Disposable desktop test", packageId, processNames,
            "local_training_lab", "Local disposable desktop lab authorization",
            confirmed, expiry
        );
    }

    @Test
    void acceptsOnlyDeclaredDesktopPackagesAndValidProcessNames() {
        Instant now = Instant.now();
        var value = DesktopTargetValidation.validate(
            request("ByteDance.CapCut", List.of("CapCut", "CapCutHelper"), true,
                now.plus(1, ChronoUnit.DAYS)), now);
        assertEquals("ByteDance.CapCut", value.packageId());
        assertEquals(List.of("CapCut", "CapCutHelper"), value.processNames());
    }

    @Test
    void rejectsUnsupportedPackagesAndMalformedProcessNames() {
        Instant now = Instant.now();
        assertThrows(IllegalArgumentException.class, () ->
            DesktopTargetValidation.validate(
                request("vendor.unlisted", List.of("capcut"), true, now.plus(1, ChronoUnit.DAYS)), now));
        assertThrows(IllegalArgumentException.class, () ->
            DesktopTargetValidation.validate(
                request("ByteDance.CapCut", List.of("../notepad"), true, now.plus(1, ChronoUnit.DAYS)), now));
    }

    @Test
    void requiresAuthorizationAndFutureBoundedExpiry() {
        Instant now = Instant.now();
        assertThrows(IllegalArgumentException.class, () ->
            DesktopTargetValidation.validate(
                request("BlenderFoundation.Blender", List.of("blender"), false,
                    now.plus(1, ChronoUnit.DAYS)), now));
        assertThrows(IllegalArgumentException.class, () ->
            DesktopTargetValidation.validate(
                request("BlenderFoundation.Blender", List.of("blender"), true,
                    now.minus(1, ChronoUnit.MINUTES)), now));
        assertThrows(IllegalArgumentException.class, () ->
            DesktopTargetValidation.validate(
                request("BlenderFoundation.Blender", List.of("blender"), true,
                    now.plus(31, ChronoUnit.DAYS)), now));
    }

    @Test
    void defaultsToAccessibleUiEnginesAndPeMetadata() {
        assertEquals(List.of("winapp-cli", "pywinauto", "pefile"),
            DesktopTargetValidation.validateEngines(null));
    }

    @Test
    void acceptsProcmonOnlyAsAnExplicitEngineSelection() {
        assertTrue(DesktopTargetValidation.validateEngines(
            new DesktopSessionRequest(
                List.of("sysinternals-procmon"), 8, true, false, false
            )).contains("sysinternals-procmon"));
    }

    @Test
    void rejectsUnknownDesktopEngine() {
        assertThrows(IllegalArgumentException.class, () ->
            DesktopTargetValidation.validateEngines(
                new DesktopSessionRequest(List.of("arbitrary-tool"), 8, false, false, false)));
    }
}
