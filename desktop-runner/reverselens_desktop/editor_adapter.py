"""Shared Video Editor Adapter contract for ReverseLens.

Blender VSE (`reverselens_desktop.blender_vse`) is the first reference
implementation of this contract. Future adapters for Shotcut, Kdenlive,
OpenShot, MLT and OpenTimelineIO should implement the same capability,
project-manifest and export-verification structures without inventing
placeholder methods for unsupported features.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class EditorCapabilities:
    """Explicitly declared capabilities for an installed editor version."""

    editor_id: str
    version: str | None
    api_profile: str
    create_project: bool = False
    import_video: bool = False
    import_audio: bool = False
    import_image: bool = False
    import_image_sequence: bool = False
    import_subtitles_native: bool = False
    import_subtitles_as_text: bool = False
    timeline_move_trim_split: bool = False
    effects_modifiers: tuple[str, ...] = ()
    transitions: tuple[str, ...] = ()
    text_titles: bool = False
    keyframes: tuple[str, ...] = ()
    save_and_reopen_verify: bool = False
    local_render: bool = False
    unsupported_features: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ProjectSpec:
    """Portable blank-project configuration for editor adapters."""

    width: int = 1280
    height: int = 720
    fps: int = 30
    frame_start: int = 1
    frame_end: int = 150
    sample_rate: int = 48000
    channels: int = 2
    overwrite: bool = False

    def validate(self) -> None:
        if self.width < 16 or self.height < 16:
            raise ValueError("Project resolution must be at least 16x16.")
        if self.fps < 1 or self.fps > 240:
            raise ValueError("Project fps must be between 1 and 240.")
        if self.frame_end < self.frame_start:
            raise ValueError("frame_end must be greater than or equal to frame_start.")
        if self.sample_rate < 8000 or self.channels < 1:
            raise ValueError("Invalid audio configuration.")


@dataclass(frozen=True)
class MediaExpectation:
    """Expected stream/format properties checked via FFprobe."""

    container: str = "mp4"
    video_codec: str = "h264"
    audio_codec: str | None = "aac"
    width: int = 1280
    height: int = 720
    fps: float = 30.0
    duration_seconds: float | None = None
    duration_tolerance_seconds: float = 0.25
    audio_sample_rate: int | None = 48000
    audio_channels: int | None = 2


@dataclass
class ValidationResult:
    """Structured outcome from reopen or export validation."""

    passed: bool
    checks: dict[str, bool] = field(default_factory=dict)
    mismatches: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@runtime_checkable
class VideoEditorAdapter(Protocol):
    """Minimal contract every ReverseLens video-editor adapter implements."""

    editor_id: str

    def check_availability(self) -> dict[str, Any]:
        """Locate the editor executable/runtime and return version + capabilities."""

    def inspect_project(self, project_path: str | Path) -> dict[str, Any]:
        """Read-only inspect a local project without executing embedded scripts."""

    def create_project(
        self,
        project_path: str | Path,
        spec: ProjectSpec | None = None,
    ) -> dict[str, Any]:
        """Create and save a new disposable project file."""

    def verify_reopen(
        self,
        project_path: str | Path,
        expected: dict[str, Any],
    ) -> dict[str, Any]:
        """Reopen a saved project in a fresh process and verify persisted state."""

    def render_and_validate(
        self,
        project_path: str | Path,
        output_path: str | Path,
        *,
        expectation: MediaExpectation | None = None,
    ) -> dict[str, Any]:
        """Render locally and verify the output using ReverseLens FFprobe helper."""
