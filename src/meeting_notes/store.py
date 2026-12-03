"""One folder per meeting holding its audio and each pipeline stage's output.

Each stage reads the previous stage's files and writes its own, so any stage can be
re-run on its own (for example after changing the transcription model)."""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from math import isfinite
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from meeting_notes.files import atomic_write_text
from meeting_notes.meeting import Meeting
from meeting_notes.summary import Summary, SummaryError
from meeting_notes.transcript import Segment


class MeetingNotFound(Exception):
    pass


@dataclass(frozen=True)
class ChannelCapture:
    """One channel's entry in capture.json, written by notes-capture."""

    offset: float | None
    """Seconds from the start of the recording to the channel's first sample, or None if
    the channel received no audio."""
    all_zero: bool
    """Every sample was zero: for system audio, almost certainly blocked by macOS."""
    error: str | None = None
    """The first capture failure, even if some audio was saved."""
    duration_seconds: float | None = None
    """Successfully written audio; None for legacy metadata and WAV recovery."""

    @property
    def has_audio(self) -> bool:
        return (
            self.offset is not None
            and not self.all_zero
            and (self.error is None or (self.duration_seconds or 0) > 0)
        )


@dataclass(frozen=True)
class CaptureState:
    """Validated capture metadata, or WAV recovery with a warning for the caller."""

    captures: dict[str, ChannelCapture]
    valid_manifest: bool
    warning: str | None


class _ManifestChannel(BaseModel):
    # Native capture can add health fields without breaking older readers.
    model_config = ConfigDict(strict=True, extra="ignore")

    offset_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    all_zero: bool = False
    duration_seconds: float = Field(default=0, ge=0, allow_inf_nan=False)
    file: str | None = None
    error: str | None = None


class _Manifest(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    channels: dict[str, _ManifestChannel] = Field(min_length=1)
    started_at: datetime | None = None
    sample_rate: int = Field(default=16000, gt=0)


@dataclass(frozen=True)
class Transcription:
    """Both channels from one read; None identifies legacy flat segment files."""

    generation: str | None
    channels: dict[str, list[Segment]]


class _StoredTranscription(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    generation: str = Field(pattern=r"^[0-9a-f]{32}$")
    channels: dict[str, list[Segment]]

    @field_validator("channels")
    @classmethod
    def validate_timestamps(cls, channels: dict[str, list[Segment]]) -> dict[str, list[Segment]]:
        # Segment instances from a backend are not revalidated by Pydantic.
        for segments in channels.values():
            for segment in segments:
                if not (
                    isfinite(segment.start)
                    and isfinite(segment.end)
                    and segment.start <= segment.end
                ):
                    raise ValueError("Segment timestamps must be finite and ordered")
        return channels


class MeetingDir:
    def __init__(self, path: Path) -> None:
        self.path = path

    @property
    def id(self) -> str:
        return self.path.name

    def audio(self, channel: str) -> Path:
        return self.path / f"{channel}.wav"

    def segments_file(self, channel: str) -> Path:
        """The legacy flat path; use load_segments for authoritative channel data."""
        return self.path / f"segments.{channel}.json"

    def load_meeting(self) -> Meeting:
        data = json.loads((self.path / "meeting.json").read_text())
        return Meeting(
            title=data["title"],
            started_at=datetime.fromisoformat(data["started_at"]),
            attendees=tuple(data.get("attendees", [])),
        )

    @property
    def has_manifest(self) -> bool:
        """Whether capture.json contains valid completion metadata."""
        return self.capture_state().valid_manifest

    def capture_state(self) -> CaptureState:
        """Read completion metadata once; preserve invalid files and recover from WAVs.

        Missing optional fields support older manifests. Invalid metadata never establishes
        clean completion; callers should repair WAV headers and surface the warning."""
        manifest = self.path / "capture.json"
        try:
            data = _Manifest.model_validate_json(manifest.read_text(encoding="utf-8"))
            if not {"me", "them"}.intersection(data.channels):
                raise ValueError("no recording channels")
            for name, channel in data.channels.items():
                if channel.file is not None and channel.file != f"{name}.wav":
                    raise ValueError("channel file mismatch")
        except FileNotFoundError:
            reason = "no capture.json"
        except (OSError, UnicodeError, ValidationError, ValueError):
            reason = "capture.json is unreadable or invalid; the original file was left untouched"
        else:
            return CaptureState(
                captures={
                    name: ChannelCapture(
                        offset=channel.offset_seconds,
                        all_zero=channel.all_zero,
                        error=channel.error,
                        duration_seconds=(
                            channel.duration_seconds
                            if "duration_seconds" in channel.model_fields_set
                            else None
                        ),
                    )
                    for name, channel in data.channels.items()
                },
                valid_manifest=True,
                warning=None,
            )
        return CaptureState(
            captures={
                channel: ChannelCapture(offset=0.0, all_zero=False)
                for channel in ("me", "them")
                if self.audio(channel).is_file()
            },
            valid_manifest=False,
            warning=(
                f"The recording didn't finish cleanly ({reason}), so available WAV files are "
                "assumed to start together. Lines may be slightly out of order."
            ),
        )

    def captures(self) -> dict[str, ChannelCapture]:
        """Channel metadata, falling back to available WAVs at zero offset."""
        return self.capture_state().captures

    def save_segments(self, channel: str, segments: list[Segment]) -> None:
        """Write a legacy channel; migrated meetings must use save_transcription."""
        if self.transcription_file.exists():
            raise ValueError("Use save_transcription to replace both channels together")
        payload = [s.to_dict() for s in segments]
        atomic_write_text(self.segments_file(channel), json.dumps(payload, indent=2) + "\n")

    def load_segments(self, channel: str) -> list[Segment]:
        transcription = self.load_transcription(legacy_channels=(channel,))
        try:
            return transcription.channels[channel]
        except KeyError:
            raise FileNotFoundError(f"No transcription for channel {channel}") from None

    @property
    def transcription_file(self) -> Path:
        return self.path / "transcription.json"

    def save_transcription(self, channels: dict[str, list[Segment]]) -> None:
        """Publish all channels together; failure leaves the prior generation usable."""
        saved = _StoredTranscription(generation=uuid4().hex, channels=channels)
        atomic_write_text(self.transcription_file, saved.model_dump_json(indent=2) + "\n")

    def load_transcription(
        self, *, legacy_channels: Iterable[str] = ("me", "them")
    ) -> Transcription:
        """Read the full committed map, or only requested channels for legacy meetings."""
        try:
            text = self.transcription_file.read_text()
        except FileNotFoundError:
            channels: dict[str, list[Segment]] = {}
            for channel in legacy_channels:
                try:
                    text = self.segments_file(channel).read_text()
                except FileNotFoundError:
                    continue
                channels[channel] = [Segment.from_dict(d) for d in json.loads(text)]
            return Transcription(None, channels)
        saved = _StoredTranscription.model_validate_json(text)
        return Transcription(saved.generation, saved.channels)

    def _summary_file(self, transcription: Transcription) -> Path:
        if transcription.generation is None:
            return self.path / "summary.json"
        return self.path / f"summary.{transcription.generation}.json"

    @property
    def summary_file(self) -> Path:
        """The current generation's summary path, which may not exist yet."""
        return self._summary_file(self.load_transcription(legacy_channels=()))

    def save_summary(self, summary: Summary, *, transcription: Transcription | None = None) -> None:
        snapshot = (
            transcription
            if transcription is not None
            else self.load_transcription(legacy_channels=())
        )
        atomic_write_text(self._summary_file(snapshot), summary.model_dump_json(indent=2) + "\n")

    def load_summary(self, *, transcription: Transcription | None = None) -> Summary | None:
        """The saved summary, or None if there isn't one. Raises SummaryError if it's unreadable."""
        snapshot = (
            transcription
            if transcription is not None
            else self.load_transcription(legacy_channels=())
        )
        try:
            text = self._summary_file(snapshot).read_text()
            return Summary.model_validate_json(text)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            raise SummaryError(f"summary.json couldn't be read ({error})") from None

    def clear_summary(self, *, transcription: Transcription | None = None) -> None:
        """Removes the summary, e.g. because the transcript it summarized has changed."""
        snapshot = (
            transcription
            if transcription is not None
            else self.load_transcription(legacy_channels=())
        )
        self._summary_file(snapshot).unlink(missing_ok=True)

    def write_unless_edited(self, files: dict[Path, str]) -> list[Path]:
        """Writes generated files into the vault, except any edited since we last wrote them.

        Notes get edited in Obsidian (ticked action items, corrected names), and re-running a
        stage shouldn't silently throw that away. Returns the files left alone."""
        written_file = self.path / "written.json"
        written: dict[str, str] = (
            json.loads(written_file.read_text()) if written_file.is_file() else {}
        )
        skipped: list[Path] = []
        for path, content in files.items():
            if path.is_file():
                current = _sha256(path.read_text())
                if current != _sha256(content) and current != written.get(str(path)):
                    skipped.append(path)
                    continue
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(path, content)
            written[str(path)] = _sha256(content)
        atomic_write_text(written_file, json.dumps(written, indent=2) + "\n")
        return skipped


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class MeetingStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def create(self, meeting: Meeting) -> MeetingDir:
        """Creates the meeting's folder. A second meeting with the same title in the same
        minute (two Untitled ones, say) gets a number: "Untitled 2"."""
        self.root.mkdir(parents=True, exist_ok=True)
        title, number = meeting.title, 1
        while True:
            path = self.root / meeting.id
            try:
                path.mkdir()
                break
            except FileExistsError:
                number += 1
                meeting = replace(meeting, title=f"{title} {number}")
        payload = {
            "title": meeting.title,
            "started_at": meeting.started_at.isoformat(),
            "attendees": list(meeting.attendees),
        }
        atomic_write_text(path / "meeting.json", json.dumps(payload, indent=2) + "\n")
        return MeetingDir(path)

    def all(self) -> list[MeetingDir]:
        """Every meeting, oldest first (ids start with the date and time)."""
        if not self.root.is_dir():
            return []
        return [
            MeetingDir(path)
            for path in sorted(self.root.iterdir())
            if (path / "meeting.json").is_file()
        ]

    def get(self, meeting_id: str) -> MeetingDir:
        path = self.root / meeting_id
        if not (path / "meeting.json").is_file():
            raise MeetingNotFound(meeting_id)
        return MeetingDir(path)
