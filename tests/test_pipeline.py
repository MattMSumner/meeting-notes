import json
from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_cli import SUMMARY, FakeSummarizer, FakeTranscriber, write_capture
from test_wavfile import break_header, frames, write_wav

from meeting_notes import files
from meeting_notes.config import Config
from meeting_notes.meeting import Meeting
from meeting_notes.merge import Line
from meeting_notes.pipeline import (
    Conversation,
    conversation,
    render,
    summarize,
    transcribe,
    transcript_text,
)
from meeting_notes.render import TranscriptionStatus
from meeting_notes.store import MeetingDir, MeetingStore
from meeting_notes.summary import Summary
from meeting_notes.transcript import Segment


def test_labels_my_lines_with_my_name():
    lines = [Line(0.0, "Me", "Hi."), Line(2.0, "Them", "Hey.")]

    assert transcript_text(lines, "Sam") == "[00:00:00] Sam: Hi.\n[00:00:02] Them: Hey."


def test_a_turn_split_into_paragraphs_reaches_the_model_as_one_line():
    lines = [Line(0.0, "Me", "First."), Line(40.0, "Me", "Second."), Line(50.0, "Them", "Yes.")]

    assert transcript_text(lines, "Sam") == "[00:00:00] Sam: First. Second.\n[00:00:50] Them: Yes."


@pytest.fixture
def recording(tmp_path: Path) -> MeetingDir:
    meeting = Meeting.new("Synthetic Sync", datetime(2026, 10, 20, 14, 0, tzinfo=UTC))
    meeting_dir = MeetingStore(tmp_path / "recordings").create(meeting)
    write_capture(meeting_dir.path, them_offset=0)
    return meeting_dir


def seed_transcription(meeting_dir: MeetingDir, previous: str) -> None:
    channels = {"me": [Segment(0, 1, "Original mic.")], "them": [Segment(2, 3, "Original system.")]}
    if previous == "none":
        return
    if previous == "legacy":
        for channel, segments in channels.items():
            meeting_dir.save_segments(channel, segments)
    else:
        meeting_dir.save_transcription(channels)
    meeting_dir.save_summary(SUMMARY)


@pytest.mark.parametrize("channel_state", ["silent", "no-offset", "excluded"])
@pytest.mark.parametrize("migrated", [False, True])
def test_unused_legacy_channel_corruption_does_not_block_conversation_or_render(
    recording: MeetingDir, tmp_path: Path, channel_state: str, migrated: bool
):
    mic = [Segment(0, 1, "Healthy mic.")]
    recording.save_segments("me", mic)
    recording.save_summary(SUMMARY)
    manifest_file = recording.path / "capture.json"
    manifest = json.loads(manifest_file.read_text())
    if channel_state == "silent":
        manifest["channels"]["them"]["all_zero"] = True
    elif channel_state == "no-offset":
        manifest["channels"]["them"]["offset_seconds"] = None
    else:
        del manifest["channels"]["them"]
    manifest_file.write_text(json.dumps(manifest))
    broken = recording.segments_file("them")
    broken.write_text("{broken unused legacy channel")
    if migrated:
        recording.save_transcription({"me": mic})
        recording.save_summary(SUMMARY)

    assert recording.load_segments("me") == mic
    assert recording.load_summary() == SUMMARY
    talk = conversation(recording)

    assert talk.transcribed
    assert talk.lines == [Line(0, "Me", "Healthy mic.")]
    assert talk.transcription is not None
    assert talk.transcription.channels == {"me": mic}
    assert (talk.transcription.generation is not None) is migrated
    if channel_state == "silent":
        assert len(talk.warnings) == 1 and "silent (all zeros)" in talk.warnings[0]
    elif channel_state == "no-offset":
        assert len(talk.warnings) == 1 and 'No "Them" audio was recorded' in talk.warnings[0]
    else:
        assert talk.warnings == []
    config = Config(data_dir=recording.path.parent, notes_dir=tmp_path / "vault", model="unused")
    rendered = render(recording, talk, config)
    assert SUMMARY.overview in rendered.note.read_text()
    assert "Healthy mic." in rendered.transcript.read_text()
    assert broken.read_text() == "{broken unused legacy channel"


@pytest.mark.parametrize("corrupt_channel", ["me", "them"])
@pytest.mark.parametrize("migrated", [False, True])
def test_required_channel_corruption_is_rejected(
    recording: MeetingDir, corrupt_channel: str, migrated: bool
):
    seed_transcription(recording, "legacy")
    if migrated:
        recording.save_transcription(recording.load_transcription().channels)
        payload = json.loads(recording.transcription_file.read_text())
        payload["channels"][corrupt_channel] = [{"text": "Incomplete required segment."}]
        recording.transcription_file.write_text(json.dumps(payload))
    else:
        recording.segments_file(corrupt_channel).write_text("{broken required channel")
        assert recording.load_summary() == SUMMARY

    with pytest.raises(ValueError):
        conversation(recording)


@pytest.mark.parametrize("previous", ["none", "legacy", "generation"])
@pytest.mark.parametrize("failed_channel", ["me", "them"])
def test_failed_channel_preserves_the_previous_transcription_and_summary_until_retry(
    recording: MeetingDir, previous: str, failed_channel: str
):
    seed_transcription(recording, previous)
    original_talk = conversation(recording)
    originals = {path: path.read_bytes() for path in recording.path.iterdir()}
    replacement = {"me": [Segment(0, 1, "New mic.")], "them": [Segment(2, 3, "New system.")]}

    class FailingTranscriber(FakeTranscriber):
        def transcribe(self, audio: Path) -> list[Segment]:
            segments = super().transcribe(audio)
            # Neither successful channel work nor a failed rerun publishes partial results.
            assert conversation(recording) == original_talk
            if audio.stem == failed_channel:
                raise RuntimeError("synthetic channel failure")
            return segments

    transcriber = FailingTranscriber(replacement)
    with pytest.raises(RuntimeError, match="synthetic channel failure"):
        transcribe(recording, transcriber)

    assert [path.stem for path in transcriber.calls] == (
        ["me"] if failed_channel == "me" else ["me", "them"]
    )
    assert conversation(recording) == original_talk
    assert recording.load_summary() == (None if previous == "none" else SUMMARY)
    assert {path: path.read_bytes() for path in recording.path.iterdir()} == originals

    transcribe(recording, FakeTranscriber(replacement))

    talk = conversation(recording)
    assert talk.transcribed
    assert talk.lines == [Line(0, "Me", "New mic."), Line(2, "Them", "New system.")]
    assert recording.load_summary() is None
    assert all(
        recording.audio(c).read_bytes() == originals[recording.audio(c)] for c in replacement
    )


@pytest.mark.parametrize("previous", ["none", "legacy", "generation"])
@pytest.mark.parametrize("invalid_channel", ["me", "them"])
@pytest.mark.parametrize(
    ("start", "end"),
    [
        pytest.param(float("nan"), 1, id="nan-start"),
        pytest.param(0, float("nan"), id="nan-end"),
        pytest.param(float("inf"), 1, id="infinite-start"),
        pytest.param(0, float("inf"), id="infinite-end"),
        pytest.param(float("-inf"), 1, id="negative-infinite-start"),
        pytest.param(0, float("-inf"), id="negative-infinite-end"),
        pytest.param(2, 1, id="inverted"),
    ],
)
def test_invalid_channel_timestamps_preserve_previous_transcription_and_summary(
    recording: MeetingDir, previous: str, invalid_channel: str, start: float, end: float
):
    seed_transcription(recording, previous)
    original_talk = conversation(recording)
    originals = {path: path.read_bytes() for path in recording.path.iterdir()}
    channels = {"me": [Segment(0, 1, "New mic.")], "them": [Segment(2, 3, "New system.")]}
    channels[invalid_channel] = [Segment(start, end, "Malformed timing.")]
    transcriber = FakeTranscriber(channels)

    with pytest.raises(ValueError, match="timestamps"):
        transcribe(recording, transcriber)

    assert [path.stem for path in transcriber.calls] == ["me", "them"]
    assert conversation(recording) == original_talk
    assert recording.load_summary() == (None if previous == "none" else SUMMARY)
    assert {path: path.read_bytes() for path in recording.path.iterdir()} == originals


@pytest.mark.parametrize("previous", ["none", "legacy", "generation"])
@pytest.mark.parametrize("empty", [False, True])
def test_healthy_or_empty_transcription_publishes_without_changing_timestamps(
    recording: MeetingDir, previous: str, empty: bool
):
    seed_transcription(recording, previous)
    original = recording.load_transcription()
    originals = {path: path.read_bytes() for path in recording.path.iterdir()}
    channels: dict[str, list[Segment]] = (
        {"me": [], "them": []}
        if empty
        else {"me": [Segment(0.125, 0.125, "Mic.")], "them": [Segment(2.25, 3.875, "System.")]}
    )

    transcribe(recording, FakeTranscriber(channels))

    saved = recording.load_transcription()
    assert saved.generation is not None and saved.generation != original.generation
    assert saved.channels == channels
    assert conversation(recording).transcribed
    assert recording.load_summary() is None
    assert recording.load_summary(transcription=original) == (
        None if previous == "none" else SUMMARY
    )
    assert all(
        path.read_bytes() == content
        for path, content in originals.items()
        if path != recording.transcription_file
    )
    assert set(recording.path.iterdir()) == originals.keys() | {recording.transcription_file}


@pytest.mark.parametrize("previous", ["none", "legacy", "generation"])
@pytest.mark.parametrize("published", [False, True])
def test_interrupted_publication_exposes_a_whole_generation_and_its_matching_summary(
    recording: MeetingDir, monkeypatch: pytest.MonkeyPatch, previous: str, published: bool
):
    seed_transcription(recording, previous)
    original_talk = conversation(recording)
    original_summary = recording.load_summary()
    original_files = {path: path.read_bytes() for path in recording.path.iterdir()}
    replacement = {"me": [Segment(0, 1, "New mic.")], "them": [Segment(2, 3, "New system.")]}
    replace = files.os.replace

    def interrupt_replace(source: Path, destination: Path) -> None:
        if destination != recording.transcription_file:
            replace(source, destination)
            return
        assert conversation(recording) == original_talk
        assert recording.load_summary() == original_summary
        if published:
            replace(source, destination)
        raise KeyboardInterrupt("synthetic publication interruption")

    with monkeypatch.context() as patch:
        patch.setattr(files.os, "replace", interrupt_replace)
        with pytest.raises(KeyboardInterrupt, match="synthetic publication interruption"):
            transcribe(recording, FakeTranscriber(replacement))

    if published:
        talk = conversation(recording)
        assert talk.transcribed
        assert talk.lines == [Line(0, "Me", "New mic."), Line(2, "Them", "New system.")]
        assert recording.load_summary() is None
    else:
        assert conversation(recording) == original_talk
        assert recording.load_summary() == original_summary
    assert list(recording.path.glob("*.tmp")) == []
    assert all(
        path.read_bytes() == content
        for path, content in original_files.items()
        if path != recording.transcription_file
    )

    transcribe(recording, FakeTranscriber(replacement))
    assert conversation(recording).transcribed
    assert recording.load_transcription().channels == replacement
    assert recording.load_summary() is None


def test_conversation_presence_uses_the_committed_map_instead_of_legacy_files(
    recording: MeetingDir,
):
    seed_transcription(recording, "legacy")
    recording.save_transcription({"me": []})

    talk = conversation(recording)

    assert not talk.transcribed
    assert talk.lines == []
    with pytest.raises(FileNotFoundError):
        recording.load_segments("them")

    recording.save_transcription({"me": [], "them": []})

    assert conversation(recording).transcribed  # Empty speech is a completed channel, too.


@pytest.mark.parametrize("saved", ["none", "partial-empty", "partial-speech", "complete-empty"])
def test_render_distinguishes_missing_transcription_from_completed_empty_channels(
    recording: MeetingDir, tmp_path: Path, saved: str
):
    # Legacy files must not fill holes in the authoritative map.
    if saved != "none":
        recording.save_segments("them", [Segment(0, 1, "Stale legacy speech.")])
        channels: dict[str, list[Segment]] = {"me": []}
        if saved == "partial-speech":
            channels["me"] = [Segment(0, 1, "Available mic speech.")]
        elif saved == "complete-empty":
            channels["them"] = []
        recording.save_transcription(channels)
    talk = conversation(recording)
    expected_status = (
        "not-started" if saved == "none" else "complete" if saved == "complete-empty" else "partial"
    )
    assert talk.transcription_status == expected_status
    config = Config(data_dir=recording.path.parent, notes_dir=tmp_path / "vault", model="unused")

    rendered = render(recording, talk, config)

    for text in (rendered.note.read_text(), rendered.transcript.read_text()):
        assert "Stale legacy speech." not in text
        if saved == "complete-empty":
            assert "No speech was detected" in text
            assert "notes transcribe" not in text
        else:
            assert "No speech was detected" not in text
            assert ("Not yet transcribed" if saved == "none" else "Partially transcribed") in text
            assert f"`notes transcribe {recording.id}`" in text
            assert 'The "Them" audio has not been transcribed yet.' in text
            assert ('The "Me" audio has not been transcribed yet.' in text) == (saved == "none")
    if saved == "partial-speech":
        assert "Available mic speech." in rendered.transcript.read_text()


@pytest.mark.parametrize("unused_channel", ["unknown", "silent", "no-offset", "excluded"])
def test_stale_non_required_channels_do_not_count_as_transcription_progress(
    recording: MeetingDir, tmp_path: Path, unused_channel: str
):
    manifest_file = recording.path / "capture.json"
    manifest = json.loads(manifest_file.read_text())
    if unused_channel == "silent":
        manifest["channels"]["them"]["all_zero"] = True
    elif unused_channel == "no-offset":
        manifest["channels"]["them"]["offset_seconds"] = None
    elif unused_channel == "excluded":
        del manifest["channels"]["them"]
    manifest_file.write_text(json.dumps(manifest))
    channel = "unknown" if unused_channel == "unknown" else "them"
    recording.save_transcription({channel: [Segment(0, 1, "Stale speech.")]})
    talk = conversation(recording)
    config = Config(data_dir=recording.path.parent, notes_dir=tmp_path / "vault", model="unused")

    rendered = render(recording, talk, config)

    assert talk.transcription_status == "not-started"
    for text in (rendered.note.read_text(), rendered.transcript.read_text()):
        assert "Not yet transcribed" in text
        assert "Partially transcribed" not in text
        assert "No speech was detected" not in text
        assert "Stale speech." not in text
        assert f"`notes transcribe {recording.id}`" in text
        assert all(warning in text for warning in talk.warnings)


@pytest.mark.parametrize("channel_state", ["silent", "no-offset"])
def test_unavailable_audio_without_completed_channels_does_not_claim_no_speech(
    recording: MeetingDir, tmp_path: Path, channel_state: str
):
    manifest_file = recording.path / "capture.json"
    manifest = json.loads(manifest_file.read_text())
    for channel in manifest["channels"].values():
        if channel_state == "silent":
            channel["all_zero"] = True
        else:
            channel["offset_seconds"] = None
    manifest_file.write_text(json.dumps(manifest))
    transcribe(recording, FakeTranscriber())
    talk = conversation(recording)
    config = Config(data_dir=recording.path.parent, notes_dir=tmp_path / "vault", model="unused")

    rendered = render(recording, talk, config)

    for text in (rendered.note.read_text(), rendered.transcript.read_text()):
        assert "No speech was detected" not in text
        assert f"`notes transcribe {recording.id}`" in text
        assert all(warning in text for warning in talk.warnings)
        assert '"Me"' in text and '"Them"' in text


def test_partial_render_uses_its_snapshot_and_preserves_all_source_warnings_and_summary(
    recording: MeetingDir, tmp_path: Path
):
    recording.save_transcription({"me": [Segment(0, 1, "Available mic speech.")]})
    recording.save_summary(SUMMARY)
    talk = conversation(recording)
    talk = replace(talk, warnings=[*talk.warnings, 'The "Them" capture failed: synthetic error.'])
    # Rendering a held conversation must not re-read current completion or summary state.
    recording.save_transcription({"me": [], "them": []})
    config = Config(data_dir=recording.path.parent, notes_dir=tmp_path / "vault", model="unused")

    rendered = render(recording, talk, config)

    assert SUMMARY.overview in rendered.note.read_text()
    assert "Available mic speech." in rendered.transcript.read_text()
    for text in (rendered.note.read_text(), rendered.transcript.read_text()):
        assert "Partially transcribed" in text
        assert "No speech was detected" not in text
        assert all(warning in text for warning in talk.warnings)


@pytest.mark.parametrize(
    ("lines", "display_lines", "channels", "expected"),
    [
        ([], [], None, "Not yet transcribed"),
        ([Line(0, "Me", "Available speech.")], [], None, "Partially transcribed"),
        ([], [Line(0, "Me", "Available speech.")], None, "Partially transcribed"),
        ([], [], {}, "Not yet transcribed"),
        ([], [], {"me": []}, "Partially transcribed"),
        ([], [], {"me": [Segment(0, 1, "Available speech.")]}, "Partially transcribed"),
        ([], [], {"unknown": []}, "Not yet transcribed"),
    ],
)
def test_legacy_incomplete_constructors_render_progress_from_held_data(
    recording: MeetingDir,
    tmp_path: Path,
    lines: list[Line],
    display_lines: list[Line],
    channels: dict[str, list[Segment]] | None,
    expected: str,
):
    warnings = ["Synthetic capture warning."]
    if channels is None:
        talk = Conversation(lines, display_lines, False, warnings)
    else:
        recording.save_transcription(channels)
        talk = Conversation(lines, display_lines, False, warnings, recording.load_transcription())
    # A newer completed transcription must not determine the held conversation's status.
    recording.save_transcription({"me": [], "them": []})
    config = Config(data_dir=recording.path.parent, notes_dir=tmp_path / "vault", model="unused")

    rendered = render(recording, talk, config)

    for text in (rendered.note.read_text(), rendered.transcript.read_text()):
        assert expected in text
        assert f"`notes transcribe {recording.id}`" in text
        assert "notes summarize" not in text
        assert "No speech was detected" not in text
        assert warnings[0] in text
    if display_lines:
        assert "Available speech." in rendered.transcript.read_text()


@pytest.mark.parametrize("with_snapshot", [False, True])
def test_legacy_completed_constructors_keep_completed_empty_rendering(
    recording: MeetingDir, tmp_path: Path, with_snapshot: bool
):
    if with_snapshot:
        recording.save_transcription({"me": [], "them": []})
        talk = Conversation([], [], True, [], recording.load_transcription())
    else:
        talk = Conversation([], [], True, [])
    config = Config(data_dir=recording.path.parent, notes_dir=tmp_path / "vault", model="unused")

    rendered = render(recording, talk, config)

    for text in (rendered.note.read_text(), rendered.transcript.read_text()):
        assert "No speech was detected" in text
        assert "notes transcribe" not in text


@pytest.mark.parametrize("status", ["not-started", "partial", "complete"])
def test_explicit_conversation_status_remains_authoritative(
    recording: MeetingDir, tmp_path: Path, status: TranscriptionStatus
):
    talk = Conversation([], [], False, [], transcription_status=status)
    config = Config(data_dir=recording.path.parent, notes_dir=tmp_path / "vault", model="unused")

    rendered = render(recording, talk, config)

    for text in (rendered.note.read_text(), rendered.transcript.read_text()):
        assert ("No speech was detected" in text) == (status == "complete")
        assert ("Not yet transcribed" in text) == (status == "not-started")
        assert ("Partially transcribed" in text) == (status == "partial")


@pytest.mark.parametrize("has_speech", [False, True])
@pytest.mark.parametrize("complete", [False, True])
def test_unreadable_summary_retry_matches_the_held_transcription_status(
    recording: MeetingDir, tmp_path: Path, has_speech: bool, complete: bool
):
    channels = {"me": [Segment(0, 1, "Available speech.")] if has_speech else []}
    if complete:
        channels["them"] = []
    recording.save_transcription(channels)
    broken_summary = recording.summary_file
    broken_summary.write_text("{broken synthetic summary")
    talk = conversation(recording)
    talk = replace(talk, warnings=[*talk.warnings, "Synthetic capture error."])
    recording.save_transcription({"me": [Segment(0, 1, "New speech.")], "them": []})
    recording.save_summary(SUMMARY)
    config = Config(data_dir=recording.path.parent, notes_dir=tmp_path / "vault", model="unused")

    rendered = render(recording, talk, config)

    note = rendered.note.read_text()
    assert "> [!warning] summary.json couldn't be read" in note
    retry = "summarize" if complete else "transcribe"
    assert f"`notes {retry} {recording.id}`" in note
    assert ("notes summarize" in note) is complete
    assert SUMMARY.overview not in note
    assert broken_summary.read_text() == "{broken synthetic summary"
    assert recording.load_summary() == SUMMARY
    for text in (note, rendered.transcript.read_text()):
        assert all(warning in text for warning in talk.warnings)
        if not complete:
            assert "Partially transcribed" in text
            assert "No speech was detected" not in text


def test_conversation_keeps_one_snapshot_when_another_generation_is_published(
    recording: MeetingDir, monkeypatch: pytest.MonkeyPatch
):
    seed_transcription(recording, "generation")
    load_transcription = MeetingDir.load_transcription
    original = load_transcription(recording)
    replacement = {"me": [Segment(0, 1, "New mic.")], "them": [Segment(2, 3, "New system.")]}
    reads: list[MeetingDir] = []

    def publish_after_read(
        meeting_dir: MeetingDir, *, legacy_channels: Iterable[str] = ("me", "them")
    ):
        snapshot = load_transcription(meeting_dir, legacy_channels=legacy_channels)
        reads.append(meeting_dir)
        meeting_dir.save_transcription(replacement)
        return snapshot

    monkeypatch.setattr(MeetingDir, "load_transcription", publish_after_read)

    talk = conversation(recording)

    assert reads == [recording]
    assert talk.transcription == original
    assert talk.lines == [Line(0, "Me", "Original mic."), Line(2, "Them", "Original system.")]
    assert load_transcription(recording).channels == replacement


@pytest.mark.parametrize("previous", ["legacy", "generation"])
def test_delayed_summary_and_render_use_the_conversations_original_generation(
    recording: MeetingDir, tmp_path: Path, previous: str
):
    seed_transcription(recording, previous)
    original_talk = conversation(recording)
    original_summary = SUMMARY.model_copy(update={"overview": "Original summary."})
    replacement_summary = SUMMARY.model_copy(update={"overview": "Replacement summary."})

    class DelayedSummarizer:
        def summarize(self, meeting: Meeting, transcript: str) -> Summary:
            assert "Original mic." in transcript and "New mic." not in transcript
            recording.save_transcription({"me": [Segment(0, 1, "New mic.")], "them": []})
            recording.save_summary(replacement_summary)
            return original_summary

    summarize(recording, original_talk, DelayedSummarizer(), "Sam")

    assert recording.load_summary() == replacement_summary
    assert recording.load_summary(transcription=original_talk.transcription) == original_summary
    config = Config(data_dir=recording.path.parent, notes_dir=tmp_path / "vault", model="unused")
    rendered = render(recording, original_talk, config)
    assert "Original summary." in rendered.note.read_text()
    assert "Replacement summary." not in rendered.note.read_text()
    assert "Original mic." in rendered.transcript.read_text()
    assert "New mic." not in rendered.transcript.read_text()

    rendered = render(recording, conversation(recording), config)
    assert "Replacement summary." in rendered.note.read_text()
    assert "Original summary." not in rendered.note.read_text()
    assert "New mic." in rendered.transcript.read_text()


@pytest.mark.parametrize("previous", ["legacy", "generation"])
def test_delayed_empty_conversation_cannot_clear_or_render_a_newer_summary(
    recording: MeetingDir, tmp_path: Path, previous: str
):
    if previous == "legacy":
        for channel in ("me", "them"):
            recording.save_segments(channel, [])
    else:
        recording.save_transcription({"me": [], "them": []})
    recording.save_summary(SUMMARY)
    original_talk = conversation(recording)
    recording.save_transcription({"me": [Segment(0, 1, "New speech.")], "them": []})
    recording.save_summary(SUMMARY)
    summarizer = FakeSummarizer()

    summarize(recording, original_talk, summarizer, "Sam")

    assert summarizer.transcripts == []
    assert recording.load_summary() == SUMMARY
    assert recording.load_summary(transcription=original_talk.transcription) is None
    config = Config(data_dir=recording.path.parent, notes_dir=tmp_path / "vault", model="unused")
    rendered = render(recording, original_talk, config)
    assert "No speech was detected" in rendered.note.read_text()
    assert SUMMARY.overview not in rendered.note.read_text()


@pytest.mark.parametrize("manifest", [None, b'{"channels":'])
def test_missing_or_corrupt_manifest_repairs_wavs_and_warns_truthfully(
    tmp_path: Path, manifest: bytes | None
):
    meeting_dir = MeetingDir(tmp_path)
    if manifest is not None:
        (tmp_path / "capture.json").write_bytes(manifest)
    for channel in ("me", "them"):
        write_wav(meeting_dir.audio(channel))
        break_header(meeting_dir.audio(channel))

    class RecoveredTranscriber:
        def transcribe(self, audio: Path) -> list[Segment]:
            assert frames(audio) == 8000  # Repaired before the transcriber sees it.
            return [Segment(0, 0.5, f"Synthetic {audio.stem}.")]

    assert not conversation(meeting_dir).transcribed
    transcribe(meeting_dir, RecoveredTranscriber())
    talk = conversation(meeting_dir)

    assert talk.transcribed
    assert talk.lines == [Line(0, "Me", "Synthetic me."), Line(0, "Them", "Synthetic them.")]
    assert len(talk.warnings) == 1
    assert "didn't finish cleanly" in talk.warnings[0]
    if manifest is None:
        assert "no capture.json" in talk.warnings[0]
    else:
        assert "invalid" in talk.warnings[0]
        assert "no capture.json" not in talk.warnings[0]
        assert (tmp_path / "capture.json").read_bytes() == manifest


@pytest.mark.parametrize("duration, all_zero", [(0, False), (0.5, False), (0.5, True)])
def test_capture_failure_warns_and_only_transcribes_usable_partial_audio(
    tmp_path: Path, duration: float, all_zero: bool
):
    meeting_dir = MeetingDir(tmp_path)
    (tmp_path / "capture.json").write_text(
        json.dumps(
            {
                "channels": {
                    "me": {
                        "offset_seconds": 0.25,
                        "duration_seconds": duration,
                        "all_zero": all_zero,
                        "error": "synthetic conversion failure",
                    },
                    "them": {"offset_seconds": 0},
                }
            }
        )
    )
    for channel in ("me", "them"):
        write_wav(meeting_dir.audio(channel))
    # Stale output must not make a failed zero-frame channel look usable.
    meeting_dir.save_segments("me", [Segment(0, 0.5, "Stale synthetic speech.")])
    used: list[str] = []

    class PartialTranscriber:
        def transcribe(self, audio: Path) -> list[Segment]:
            used.append(audio.stem)
            return [Segment(0, 0.5, f"Saved {audio.stem}.")]

    usable = duration > 0 and not all_zero
    assert not conversation(meeting_dir).transcribed  # The healthy channel still needs work.
    transcribe(meeting_dir, PartialTranscriber())
    talk = conversation(meeting_dir)

    assert talk.transcribed
    assert used == (["me", "them"] if usable else ["them"])
    assert meeting_dir.load_segments("them") == [Segment(0, 0.5, "Saved them.")]
    assert talk.lines == [Line(0, "Them", "Saved them.")] + (
        [Line(0.25, "Me", "Saved me.")] if usable else []
    )
    assert len(talk.warnings) == 1
    assert '"Me" capture failed: synthetic conversion failure' in talk.warnings[0]
    assert ("Only the audio saved before the failure" in talk.warnings[0]) == usable
    assert ("No usable audio was saved" in talk.warnings[0]) == (not usable)
    assert "blocked capture" not in talk.warnings[0]
    assert "didn't finish cleanly" not in talk.warnings[0]


@pytest.mark.parametrize(
    ("point", "speech", "warns"),
    [
        ("2026 releases.", "Hello.", True),
        ("45 minutes.", "Hello.", True),
        ("$70 total.", "Hello.", True),
        ("90 people.", "Hello.", True),
        ("33 minutes.", "Hello.", True),
        ("$70k total.", "Seventy dollars.", True),
        ("$70 total.", "Seventy thousand dollars.", True),
        ("$80-90k total.", "Eighty to ninety thousand dollars.", False),
        ("45 minutes.", "Forty five minutes.", False),
        ("2026 releases.", "Releases in 2026.", False),
        ("$70 total.", "Seventy dollars.", False),
        ("90 people.", "Ninety people.", False),
        ("$100 billion.", "$100,000-1.5M.", True),
        ("$100,000-$1,500,000.", "$100,000-1.5M.", False),
        ("$500k.", "$500-2k.", True),
        ("$500-$2,000.", "$500-2k.", False),
        ("$800k.", "Eight hundred to two thousand.", True),
        ("$800-$2,000.", "Eight hundred to two thousand.", False),
        ("70.5 hours.", "Seventy point five hours.", False),
        ("70.056 hours.", "Seventy point zero five six hours.", False),
        ("$1,500,000.", "One point five million dollars.", False),
        ("70.5 hours.", "Seventy point fifty five hours.", True),
        ("70.5 hours.", "Seventy point zero five hours.", True),
        ("70.5 hours.", "Seventy point, five hours.", True),
        ("$70.5k.", "Seventy point five dollars.", True),
        ("70.5 hours.", "Seventy point five6 hours.", True),
        ("70.5 hours.", "70 point five6 hours.", True),
        ("70.5 hours.", "Seventy point five oh hours.", True),
        ("70.5 hours.", "70 point five oh hours.", True),
        ("70.5 hours.", "Seventy point five oh six hours.", True),
        ("70.5 hours.", "70 point five oh six hours.", True),
        ("70.5 hours.", "70 point five, six hours.", False),
        ("70.5 hours.", "70 point five\nsix hours.", False),
        ("70.5 hours.", "70 point five [00:00:34] six hours.", False),
    ],
)
def test_render_validates_numbers_against_speech_only(
    tmp_path: Path, point: str, speech: str, warns: bool
):
    config = Config(data_dir=tmp_path / "data", notes_dir=tmp_path / "notes", model="unused")
    meeting_dir = MeetingStore(config.data_dir).create(
        Meeting.new("Budget 70", datetime(2026, 12, 3, 14, 45), ("Agent 90",))
    )
    meeting_dir.save_summary(Summary(overview=point, key_points=[], decisions=[], action_items=[]))
    lines = [Line(33.0, "Me", speech)]

    rendered = render(meeting_dir, Conversation(lines, lines, True, []), config)

    assert ("> [!warning] Nobody said" in rendered.note.read_text()) is warns


def test_render_does_not_join_spoken_decimals_across_speakers(tmp_path: Path):
    config = Config(data_dir=tmp_path / "data", notes_dir=tmp_path / "notes", model="unused")
    meeting_dir = MeetingStore(config.data_dir).create(
        Meeting.new("Synthetic Sync", datetime(2026, 12, 3, 14, 45))
    )
    meeting_dir.save_summary(
        Summary(overview="70.5 hours.", key_points=[], decisions=[], action_items=[])
    )
    lines = [Line(0, "Me", "Seventy point"), Line(1, "Them", "five hours.")]

    rendered = render(meeting_dir, Conversation(lines, lines, True, []), config)

    assert "> [!warning] Nobody said this number in the meeting: 70.5." in rendered.note.read_text()
