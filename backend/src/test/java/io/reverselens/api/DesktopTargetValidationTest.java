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
        assertEquals("capcut", value.applicationId());
        assertEquals(List.of("CapCut", "CapCutHelper"), value.processNames());
    }

    @Test
    void acceptsRegistryApplicationIdsIncludingPreinstalledOnlyTargets() {
        Instant now = Instant.now();
        var premiere = new DesktopTargetRequest(
            "Adobe Premiere Pro lab", null, List.of("Adobe Premiere Pro"),
            "local_training_lab", "Local disposable desktop lab authorization",
            true, now.plus(1, ChronoUnit.DAYS),
            "premiere-pro", "preinstalled_only"
        );
        var validated = DesktopTargetValidation.validate(premiere, now);
        assertEquals("premiere-pro", validated.applicationId());
        assertNull(validated.packageId());
        assertEquals("preinstalled_only", validated.installationMode());

        var npp = new DesktopTargetRequest(
            "Notepad++ lab", null, List.of("notepad++"),
            "local_training_lab", "Local disposable desktop lab authorization",
            true, now.plus(1, ChronoUnit.DAYS),
            "notepad-plus-plus", null
        );
        assertEquals("Notepad++.Notepad++", DesktopTargetValidation.validate(npp, now).packageId());
    }

    @Test
    void rejectsMismatchedOrArbitraryPackageIds() {
        Instant now = Instant.now();
        var mismatch = new DesktopTargetRequest(
            "Mismatch", "VideoLAN.VLC", List.of("blender"),
            "local_training_lab", "Local disposable desktop lab authorization",
            true, now.plus(1, ChronoUnit.DAYS),
            "blender", null
        );
        assertThrows(IllegalArgumentException.class, () -> DesktopTargetValidation.validate(mismatch, now));

        var preinstalledWithPkg = new DesktopTargetRequest(
            "Premiere bad pkg", "Adobe.Fake", List.of("Adobe Premiere Pro"),
            "local_training_lab", "Local disposable desktop lab authorization",
            true, now.plus(1, ChronoUnit.DAYS),
            "premiere-pro", null
        );
        assertThrows(IllegalArgumentException.class, () -> DesktopTargetValidation.validate(preinstalledWithPkg, now));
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
