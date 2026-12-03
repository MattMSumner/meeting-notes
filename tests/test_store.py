import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from meeting_notes import files
from meeting_notes.meeting import Meeting
from meeting_notes.store import ChannelCapture, MeetingDir, MeetingNotFound, MeetingStore
from meeting_notes.summary import Summary, SummaryError
from meeting_notes.transcript import Segment

STARTED = datetime(2026, 10, 20, 14, 5, tzinfo=timezone(timedelta(hours=-4)))


def test_round_trips_a_meeting(tmp_path: Path):
    store = MeetingStore(tmp_path)
    meeting = Meeting.new("Weekly Sync", STARTED)

    created = store.create(meeting)

    assert created.path == tmp_path / "2026-10-20-1405-weekly-sync"
    assert store.get(created.id).load_meeting() == meeting


def test_round_trips_segments_per_channel(tmp_path: Path):
    meeting_dir = MeetingStore(tmp_path).create(Meeting.new("Sync", STARTED))
    segments = [Segment(0.0, 1.5, "Hello."), Segment(2.0, 3.25, "Shall we start?")]

    meeting_dir.save_segments("me", segments)

    assert meeting_dir.load_segments("me") == segments
    assert meeting_dir.segments_file("me").name == "segments.me.json"


@pytest.mark.parametrize("corrupt_channel", ["me", "them"])
def test_legacy_segment_reads_ignore_unrelated_corruption(tmp_path: Path, corrupt_channel: str):
    meeting_dir = MeetingDir(tmp_path)
    healthy_channel = "them" if corrupt_channel == "me" else "me"
    segments = [Segment(0, 1, "Healthy channel.")]
    meeting_dir.save_segments(healthy_channel, segments)
    meeting_dir.segments_file(corrupt_channel).write_text("{broken legacy channel")

    assert meeting_dir.load_segments(healthy_channel) == segments
    with pytest.raises(ValueError):
        meeting_dir.load_segments(corrupt_channel)


@pytest.mark.parametrize("corrupt_channel", ["me", "them"])
def test_legacy_summary_operations_do_not_decode_channel_files(
    tmp_path: Path, corrupt_channel: str
):
    meeting_dir = MeetingDir(tmp_path)
    healthy_channel = "them" if corrupt_channel == "me" else "me"
    meeting_dir.save_segments(healthy_channel, [Segment(0, 1, "Healthy channel.")])
    broken = meeting_dir.segments_file(corrupt_channel)
    broken.write_text("{broken legacy channel")
    summary = Summary(overview="Healthy summary.", key_points=[], decisions=[], action_items=[])

    assert meeting_dir.summary_file == tmp_path / "summary.json"
    meeting_dir.save_summary(summary)
    assert meeting_dir.load_summary() == summary
    meeting_dir.clear_summary()
    assert meeting_dir.load_summary() is None
    assert broken.read_text() == "{broken legacy channel"


def test_migrated_transcription_ignores_legacy_channel_selection(tmp_path: Path):
    meeting_dir = MeetingDir(tmp_path)
    meeting_dir.segments_file("them").write_text("{broken legacy channel")
    channels = {"me": [Segment(0, 1, "Mic.")], "them": [Segment(2, 3, "System.")]}
    meeting_dir.save_transcription(channels)

    assert meeting_dir.load_transcription(legacy_channels=("me",)).channels == channels
    assert meeting_dir.load_transcription(legacy_channels=()).channels == channels
    assert meeting_dir.load_segments("them") == channels["them"]


@pytest.mark.parametrize("invalid_json", [False, True])
def test_migrated_reads_reject_invalid_committed_state_instead_of_using_flat_files(
    tmp_path: Path, invalid_json: bool
):
    meeting_dir = MeetingDir(tmp_path)
    channels = {"me": [Segment(0, 1, "Healthy mic.")], "them": [Segment(2, 3, "Healthy system.")]}
    for channel, segments in channels.items():
        meeting_dir.save_segments(channel, segments)
    meeting_dir.save_summary(
        Summary(overview="Legacy summary.", key_points=[], decisions=[], action_items=[])
    )
    meeting_dir.save_transcription(channels)
    payload = json.loads(meeting_dir.transcription_file.read_text())
    payload["channels"]["them"] = [{"text": "Incomplete segment."}]
    meeting_dir.transcription_file.write_text("{broken" if invalid_json else json.dumps(payload))

    for read in (
        lambda: meeting_dir.load_transcription(legacy_channels=("me",)),
        lambda: meeting_dir.load_transcription(legacy_channels=()),
        lambda: meeting_dir.load_segments("me"),
        meeting_dir.load_summary,
    ):
        with pytest.raises(ValueError):
            read()


@pytest.mark.parametrize("corrupt_channel", ["me", "them"])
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
def test_invalid_current_timestamps_refuse_legacy_channels_and_summaries(
    tmp_path: Path, corrupt_channel: str, start: float, end: float
):
    meeting_dir = MeetingDir(tmp_path)
    channels = {"me": [Segment(0, 1, "Legacy mic.")], "them": [Segment(2, 3, "Legacy system.")]}
    summary = Summary(overview="Synthetic summary.", key_points=[], decisions=[], action_items=[])
    for channel, segments in channels.items():
        meeting_dir.save_segments(channel, segments)
    meeting_dir.save_summary(summary)
    meeting_dir.save_transcription(channels)
    meeting_dir.save_summary(summary)
    payload = json.loads(meeting_dir.transcription_file.read_text())
    payload["channels"][corrupt_channel][0].update(start=start, end=end)
    meeting_dir.transcription_file.write_text(json.dumps(payload))
    originals = {path: path.read_bytes() for path in tmp_path.iterdir()}

    for read in (
        lambda: meeting_dir.load_transcription(legacy_channels=("me",)),
        lambda: meeting_dir.load_transcription(legacy_channels=()),
        lambda: meeting_dir.load_segments("me"),
        lambda: meeting_dir.summary_file,
        meeting_dir.load_summary,
        lambda: meeting_dir.save_summary(summary),
        meeting_dir.clear_summary,
    ):
        with pytest.raises(ValueError, match="timestamps"):
            read()
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == originals


def test_transcription_migration_preserves_legacy_files_and_associates_summaries(tmp_path: Path):
    meeting_dir = MeetingDir(tmp_path)
    original = [Segment(0, 1, "Original.")]
    replacement = {"me": [Segment(0, 1, "New mic.")], "them": [Segment(2, 3, "New system.")]}
    summary = Summary(overview="Original summary.", key_points=[], decisions=[], action_items=[])
    for channel in ("me", "them"):
        meeting_dir.save_segments(channel, original)
    meeting_dir.save_summary(summary)
    legacy = meeting_dir.load_transcription()
    originals = {path: path.read_bytes() for path in tmp_path.iterdir()}

    meeting_dir.save_transcription(replacement)

    snapshot = meeting_dir.load_transcription()
    assert legacy.generation is None
    assert snapshot.generation is not None
    assert snapshot.channels == replacement
    assert meeting_dir.load_segments("me") == replacement["me"]
    assert meeting_dir.load_segments("them") == replacement["them"]
    assert meeting_dir.load_summary() is None
    assert meeting_dir.load_summary(transcription=legacy) == summary
    assert all(path.read_bytes() == content for path, content in originals.items())

    updated = summary.model_copy(update={"overview": "Updated summary."})
    meeting_dir.save_summary(updated)

    assert meeting_dir.load_summary() == updated
    assert meeting_dir.summary_file.name == f"summary.{snapshot.generation}.json"
    assert Summary.model_validate_json(meeting_dir.summary_file.read_text()) == updated
    assert meeting_dir.load_summary(transcription=legacy) == summary


def test_migrated_meetings_reject_individual_channel_writes(tmp_path: Path):
    meeting_dir = MeetingDir(tmp_path)
    meeting_dir.save_segments("me", [Segment(0, 1, "Legacy.")])
    meeting_dir.save_transcription({"me": [Segment(0, 1, "Committed.")]})
    originals = {path: path.read_bytes() for path in tmp_path.iterdir()}

    with pytest.raises(ValueError, match="save_transcription"):
        meeting_dir.save_segments("me", [Segment(0, 1, "Partial replacement.")])

    assert all(path.read_bytes() == content for path, content in originals.items())
    assert meeting_dir.load_segments("me") == [Segment(0, 1, "Committed.")]


@pytest.mark.parametrize(
    "content",
    [
        '{"generation":',
        "null",
        '{"generation": "../../other", "channels": {}}',
        '{"generation": "' + "a" * 32 + '", "channels": {"me": [{"text": "Incomplete."}]}}',
    ],
)
def test_invalid_transcription_never_falls_back_to_legacy_files(tmp_path: Path, content: str):
    meeting_dir = MeetingDir(tmp_path)
    meeting_dir.save_segments("me", [Segment(0, 1, "Legacy.")])
    meeting_dir.transcription_file.write_text(content)

    with pytest.raises(ValueError):
        meeting_dir.load_transcription()
    with pytest.raises(ValueError):
        meeting_dir.load_segments("me")


def test_late_summary_save_and_clear_leave_the_current_summary_untouched(tmp_path: Path):
    meeting_dir = MeetingDir(tmp_path)
    summary = Summary(overview="Original summary.", key_points=[], decisions=[], action_items=[])
    meeting_dir.save_transcription({"me": [Segment(0, 1, "Original.")]})
    original = meeting_dir.load_transcription()
    meeting_dir.save_transcription({"me": [Segment(0, 1, "Replacement.")]})
    updated = summary.model_copy(update={"overview": "Updated summary."})
    meeting_dir.save_summary(updated)

    meeting_dir.save_summary(summary, transcription=original)

    assert meeting_dir.load_summary() == updated
    assert meeting_dir.load_summary(transcription=original) == summary

    meeting_dir.clear_summary(transcription=original)

    assert meeting_dir.load_summary() == updated
    assert meeting_dir.load_summary(transcription=original) is None


def test_failed_summary_replacement_preserves_both_generations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    meeting_dir = MeetingDir(tmp_path)
    summary = Summary(overview="Original summary.", key_points=[], decisions=[], action_items=[])
    meeting_dir.save_transcription({"me": [Segment(0, 1, "Original.")]})
    original = meeting_dir.load_transcription()
    meeting_dir.save_summary(summary)
    meeting_dir.save_transcription({"me": [Segment(0, 1, "Replacement.")]})
    updated = summary.model_copy(update={"overview": "Updated summary."})
    meeting_dir.save_summary(updated)
    target = meeting_dir.summary_file
    originals = {path: path.read_bytes() for path in tmp_path.iterdir()}
    replace = files.os.replace

    def fail_replace(source: Path, destination: Path) -> None:
        if destination == target:
            raise OSError("synthetic summary publication failure")
        replace(source, destination)

    monkeypatch.setattr(files.os, "replace", fail_replace)

    with pytest.raises(OSError, match="synthetic summary publication failure"):
        meeting_dir.save_summary(summary)

    assert meeting_dir.load_summary() == updated
    assert meeting_dir.load_summary(transcription=original) == summary
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == originals


def test_audio_path_per_channel(tmp_path: Path):
    meeting_dir = MeetingStore(tmp_path).create(Meeting.new("Sync", STARTED))

    assert meeting_dir.audio("me") == meeting_dir.path / "me.wav"


def test_a_second_meeting_with_the_same_title_in_the_same_minute_gets_a_number(tmp_path: Path):
    store = MeetingStore(tmp_path)
    first = store.create(Meeting.new("Untitled", STARTED))

    second = store.create(Meeting.new("Untitled", STARTED))
    third = store.create(Meeting.new("Untitled", STARTED))

    assert first.load_meeting().title == "Untitled"
    assert second.load_meeting().title == "Untitled 2"
    assert third.load_meeting().title == "Untitled 3"
    # So their notes don't overwrite each other in the vault either.
    assert len({m.load_meeting().note_stem for m in (first, second, third)}) == 3


def test_unknown_meeting_id(tmp_path: Path):
    with pytest.raises(MeetingNotFound):
        MeetingStore(tmp_path).get("2026-10-20-1405-nope")


def test_reads_channel_captures_from_capture_json(tmp_path: Path):
    meeting_dir = MeetingStore(tmp_path).create(Meeting.new("Sync", STARTED))
    manifest = {
        "started_at": "2026-10-20T18:05:00Z",
        "sample_rate": 16000,
        "channels": {
            "me": {
                "file": "me.wav",
                "offset_seconds": 0.002,
                "duration_seconds": 30,
                "all_zero": False,
            },
            "them": {
                "file": "them.wav",
                "offset_seconds": 0.027,
                "duration_seconds": 30,
                "all_zero": True,
            },
        },
    }
    (meeting_dir.path / "capture.json").write_text(json.dumps(manifest))

    captures = meeting_dir.captures()

    assert captures == {
        "me": ChannelCapture(offset=0.002, all_zero=False, duration_seconds=30),
        "them": ChannelCapture(offset=0.027, all_zero=True, duration_seconds=30),
    }
    assert captures["me"].has_audio
    assert not captures["them"].has_audio


def test_channel_without_audio_has_no_offset(tmp_path: Path):
    meeting_dir = MeetingStore(tmp_path).create(Meeting.new("Sync", STARTED))
    (meeting_dir.path / "capture.json").write_text(
        '{"channels": {"them": {"file": "them.wav", "duration_seconds": 0, "all_zero": false}}}'
    )

    assert meeting_dir.captures() == {
        "them": ChannelCapture(offset=None, all_zero=False, duration_seconds=0)
    }
    assert not meeting_dir.captures()["them"].has_audio


def test_meetings_recorded_before_notes_capture_are_mic_only(tmp_path: Path):
    meeting_dir = MeetingStore(tmp_path).create(Meeting.new("Sync", STARTED))
    assert meeting_dir.captures() == {}

    meeting_dir.audio("me").write_bytes(b"audio")

    assert meeting_dir.captures() == {"me": ChannelCapture(offset=0.0, all_zero=False)}


def test_recording_that_crashed_before_capture_json_keeps_both_channels(tmp_path: Path):
    meeting_dir = MeetingStore(tmp_path).create(Meeting.new("Sync", STARTED))
    meeting_dir.audio("me").write_bytes(b"audio")
    meeting_dir.audio("them").write_bytes(b"audio")

    assert not meeting_dir.has_manifest
    assert meeting_dir.captures() == {
        "me": ChannelCapture(offset=0.0, all_zero=False),
        "them": ChannelCapture(offset=0.0, all_zero=False),
    }


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b'{"channels":',
        b"\xff",
        b"null",
        b"[]",
        b"{}",
        b'{"channels": []}',
        b'{"channels": {}}',
        b'{"channels": {"me": null}}',
        b'{"channels": {"me": []}}',
        b'{"channels": {"other": {}}}',
        b'{"channels": {"me": {"offset_seconds": "0.2"}}}',
        b'{"channels": {"me": {"offset_seconds": true}}}',
        b'{"channels": {"me": {"offset_seconds": -1}}}',
        b'{"channels": {"me": {"offset_seconds": NaN}}}',
        b'{"channels": {"me": {"offset_seconds": Infinity}}}',
        b'{"channels": {"me": {"offset_seconds": 1e309}}}',
        b'{"channels": {"me": {"all_zero": "false"}}}',
        b'{"channels": {"me": {"duration_seconds": -1}}}',
        b'{"channels": {"me": {"error": 42}}}',
        b'{"channels": {"me": {"error": []}}}',
        b'{"channels": {"me": {"file": "them.wav"}}}',
        b'{"channels": {"me": {}}, "sample_rate": 0}',
        b'{"channels": {"me": {}}, "started_at": "invalid"}',
    ],
)
def test_invalid_manifest_is_preserved_and_recovers_available_audio(tmp_path: Path, content: bytes):
    meeting_dir = MeetingDir(tmp_path)
    manifest = tmp_path / "capture.json"
    manifest.write_bytes(content)
    meeting_dir.audio("me").write_bytes(b"synthetic audio")
    meeting_dir.audio("them").write_bytes(b"synthetic audio")

    state = meeting_dir.capture_state()

    assert not state.valid_manifest
    assert not meeting_dir.has_manifest
    assert state.warning is not None
    assert "invalid" in state.warning
    assert "no capture.json" not in state.warning
    assert state.captures == {
        "me": ChannelCapture(offset=0.0, all_zero=False),
        "them": ChannelCapture(offset=0.0, all_zero=False),
    }
    assert meeting_dir.captures() == state.captures
    assert manifest.read_bytes() == content
    assert set(tmp_path.iterdir()) == {manifest, *(meeting_dir.audio(c) for c in ("me", "them"))}


def test_missing_manifest_warning_and_recovery_only_use_existing_wavs(tmp_path: Path):
    meeting_dir = MeetingDir(tmp_path)
    meeting_dir.audio("me").write_bytes(b"synthetic audio")

    state = meeting_dir.capture_state()

    assert not state.valid_manifest
    assert state.warning is not None and "no capture.json" in state.warning
    assert "invalid" not in state.warning
    assert state.captures == {"me": ChannelCapture(offset=0.0, all_zero=False)}
    assert not (tmp_path / "capture.json").exists()


def test_minimal_manifest_and_additive_health_fields_remain_compatible(tmp_path: Path):
    meeting_dir = MeetingDir(tmp_path)
    (tmp_path / "capture.json").write_text(
        '{"channels": {"me": {"offset_seconds": 0}, "them": {"error": "synthetic failure"}},'
        ' "future_health": {"status": "partial"}}'
    )

    state = meeting_dir.capture_state()

    assert state.valid_manifest
    assert meeting_dir.has_manifest
    assert state.warning is None
    assert state.captures == {
        "me": ChannelCapture(offset=0.0, all_zero=False),
        "them": ChannelCapture(offset=None, all_zero=False, error="synthetic failure"),
    }


@pytest.mark.parametrize("duration, usable", [(None, False), (0, False), (0.25, True)])
def test_failed_channel_only_uses_successfully_written_partial_audio(
    tmp_path: Path, duration: float | None, usable: bool
):
    meeting_dir = MeetingDir(tmp_path)
    channel: dict[str, object] = {
        "offset_seconds": 0.125,
        "all_zero": False,
        "error": "synthetic write failure",
    }
    if duration is not None:
        channel["duration_seconds"] = duration
    (tmp_path / "capture.json").write_text(json.dumps({"channels": {"me": channel}}))

    state = meeting_dir.capture_state()

    assert state.valid_manifest
    assert state.warning is None
    assert state.captures["me"].error == "synthetic write failure"
    assert state.captures["me"].duration_seconds == duration
    assert state.captures["me"].has_audio == usable


def test_legacy_channel_construction_keeps_audio_usable():
    capture = ChannelCapture(offset=0, all_zero=False)

    assert capture.error is None
    assert capture.has_audio


def test_unreadable_manifest_uses_wav_recovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    meeting_dir = MeetingDir(tmp_path)
    manifest = tmp_path / "capture.json"
    manifest.write_text('{"channels": {"me": {"offset_seconds": 0}}}')
    meeting_dir.audio("me").write_bytes(b"synthetic audio")
    read_text = Path.read_text

    def fail_read(path: Path, *args: object, **kwargs: object) -> str:
        if path == manifest:
            raise PermissionError("synthetic read failure")
        return read_text(path)  # Only capture.json is read in this test.

    monkeypatch.setattr(Path, "read_text", fail_read)

    state = meeting_dir.capture_state()

    assert not state.valid_manifest
    assert state.warning is not None and "unreadable" in state.warning
    assert state.captures["me"].has_audio
    assert manifest.is_file()


@pytest.mark.parametrize("output", ["segments", "summary", "vault", "journal"])
def test_failed_store_replacement_preserves_valid_saved_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, output: str
):
    meeting_dir = MeetingStore(tmp_path / "meetings").create(Meeting.new("Sync", STARTED))
    summary = Summary(overview="Original.", key_points=[], decisions=[], action_items=[])
    meeting_dir.save_segments("me", [Segment(0, 1, "Original.")])
    meeting_dir.save_summary(summary)
    note = tmp_path / "vault" / "note.md"
    meeting_dir.write_unless_edited({note: "Original."})
    targets = {
        "segments": meeting_dir.segments_file("me"),
        "summary": meeting_dir.summary_file,
        "vault": note,
        "journal": meeting_dir.path / "written.json",
    }
    target = targets[output]
    original = target.read_bytes()
    journal = (meeting_dir.path / "written.json").read_bytes()
    replace = files.os.replace

    def fail_replace(source: Path, destination: Path) -> None:
        if destination == target:
            raise OSError("synthetic replace failure")
        replace(source, destination)

    monkeypatch.setattr(files.os, "replace", fail_replace)

    with pytest.raises(OSError, match="synthetic replace failure"):
        if output == "segments":
            meeting_dir.save_segments("me", [Segment(0, 1, "Replacement.")])
        elif output == "summary":
            meeting_dir.save_summary(summary.model_copy(update={"overview": "Replacement."}))
        else:
            meeting_dir.write_unless_edited({note: "Replacement."})

    assert target.read_bytes() == original
    assert (meeting_dir.path / "written.json").read_bytes() == journal
    assert list(tmp_path.rglob("*.tmp")) == []


def test_failed_meeting_metadata_write_does_not_publish_partial_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    store = MeetingStore(tmp_path)

    def fail_replace(source: Path, destination: Path) -> None:
        assert destination.name == "meeting.json"
        assert json.loads(source.read_text())["title"] == "Sync"
        raise OSError("synthetic replace failure")

    monkeypatch.setattr(files.os, "replace", fail_replace)

    with pytest.raises(OSError, match="synthetic replace failure"):
        store.create(Meeting.new("Sync", STARTED))

    assert store.all() == []
    assert list(tmp_path.rglob("meeting.json")) == []
    assert list(tmp_path.rglob("*.tmp")) == []


def test_write_unless_edited_overwrites_its_own_output(tmp_path: Path):
    meeting_dir = MeetingDir(tmp_path / "meeting")
    meeting_dir.path.mkdir()
    note = tmp_path / "vault" / "note.md"

    assert meeting_dir.write_unless_edited({note: "first"}) == []
    assert meeting_dir.write_unless_edited({note: "second"}) == []
    assert note.read_text() == "second"


def test_write_unless_edited_keeps_edits_made_in_the_vault(tmp_path: Path):
    meeting_dir = MeetingDir(tmp_path / "meeting")
    meeting_dir.path.mkdir()
    note = tmp_path / "vault" / "note.md"
    transcript = tmp_path / "vault" / "transcripts" / "note.md"  # same name, other folder
    meeting_dir.write_unless_edited({note: "generated", transcript: "generated"})
    note.write_text("generated, then edited")

    skipped = meeting_dir.write_unless_edited({note: "regenerated", transcript: "regenerated"})

    assert skipped == [note]
    assert note.read_text() == "generated, then edited"
    assert transcript.read_text() == "regenerated"
    # Once moved away, it's written again.
    note.unlink()
    assert meeting_dir.write_unless_edited({note: "regenerated"}) == []


def test_an_unreadable_summary_is_a_summary_error(tmp_path: Path):
    meeting_dir = MeetingDir(tmp_path)
    meeting_dir.summary_file.write_text('{"overview": "cut off mid-wri')

    with pytest.raises(SummaryError, match="summary.json couldn't be read"):
        meeting_dir.load_summary()


def test_attendees_round_trip_and_older_meetings_have_none(tmp_path: Path):
    store = MeetingStore(tmp_path)
    meeting_dir = store.create(Meeting.new("Sync", STARTED, ("Alex Doe",)))
    assert meeting_dir.load_meeting().attendees == ("Alex Doe",)

    older = tmp_path / "2026-10-20-0900-old"
    older.mkdir()
    (older / "meeting.json").write_text(
        '{"title": "Old", "started_at": "2026-10-20T09:00:00-04:00"}'
    )
    assert MeetingDir(older).load_meeting().attendees == ()
