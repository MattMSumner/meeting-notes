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
