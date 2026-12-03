import json
from pathlib import Path

import pytest
from test_wavfile import break_header, frames, write_wav

from meeting_notes.merge import Line
from meeting_notes.pipeline import conversation, transcribe, transcript_text
from meeting_notes.store import MeetingDir
from meeting_notes.transcript import Segment


def test_labels_my_lines_with_my_name():
    lines = [Line(0.0, "Me", "Hi."), Line(2.0, "Them", "Hey.")]

    assert transcript_text(lines, "Sam") == "[00:00:00] Sam: Hi.\n[00:00:02] Them: Hey."


def test_a_turn_split_into_paragraphs_reaches_the_model_as_one_line():
    lines = [Line(0.0, "Me", "First."), Line(40.0, "Me", "Second."), Line(50.0, "Them", "Yes.")]

    assert transcript_text(lines, "Sam") == "[00:00:00] Sam: First. Second.\n[00:00:50] Them: Yes."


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
