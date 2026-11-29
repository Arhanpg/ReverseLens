package io.reverselens.api;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

class WebCaptureLifecycleTest {
    @Test
    void queuedRunCanStart() {
        assertEquals("running", WebCaptureLifecycle.workerTransition("queued", "running"));
    }

    @Test
    void queuedRunCanBeCancelledWithoutStarting() {
        assertEquals("cancelled", WebCaptureLifecycle.workerTransition("queued", "cancelled"));
    }

    @Test
    void runningRunCanFinishSuccessfullyOrPartially() {
        assertEquals("succeeded", WebCaptureLifecycle.workerTransition("running", "succeeded"));
        assertEquals("partial", WebCaptureLifecycle.workerTransition("running", "partial"));
    }

    @Test
    void cancellationRequestWinsAgainstLateWorkerSuccessOrFailure() {
        assertEquals("cancelled", WebCaptureLifecycle.workerTransition("cancel_requested", "succeeded"));
        assertEquals("cancelled", WebCaptureLifecycle.workerTransition("cancel_requested", "failed"));
        assertEquals("cancelled", WebCaptureLifecycle.workerTransition("cancel_requested", "cancelled"));
    }

    @Test
    void cancellationAcknowledgementIsIdempotent() {
        assertEquals("cancelled", WebCaptureLifecycle.workerTransition("cancelled", "cancelled"));
    }

    @Test
    void staleWorkerRecoveryReleasesRunningAndPendingCancellationJobs() {
        assertEquals("failed", WebCaptureLifecycle.recoveryTransition("running"));
        assertEquals("cancelled", WebCaptureLifecycle.recoveryTransition("cancel_requested"));
    }

    @Test
    void staleWorkerRecoveryRejectsQueuedAndTerminalJobs() {
        assertThrows(IllegalArgumentException.class,
            () -> WebCaptureLifecycle.recoveryTransition("queued"));
        assertThrows(IllegalArgumentException.class,
            () -> WebCaptureLifecycle.recoveryTransition("succeeded"));
    }

    @Test
    void terminalRunCannotBeReopened() {
        assertThrows(IllegalArgumentException.class,
            () -> WebCaptureLifecycle.workerTransition("cancelled", "running"));
        assertThrows(IllegalArgumentException.class,
            () -> WebCaptureLifecycle.workerTransition("succeeded", "failed"));
    }

    @Test
    void unknownAndNullWorkerStatesAreRejected() {
        assertThrows(IllegalArgumentException.class,
            () -> WebCaptureLifecycle.workerTransition("running", "mystery"));
        assertThrows(IllegalArgumentException.class,
            () -> WebCaptureLifecycle.workerTransition("running", null));
    }
}
