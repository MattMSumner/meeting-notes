from datetime import datetime
from pathlib import Path

import pytest

from meeting_notes.config import Config
from meeting_notes.meeting import Meeting
from meeting_notes.merge import Line
from meeting_notes.pipeline import Conversation, render, transcript_text
from meeting_notes.store import MeetingStore
from meeting_notes.summary import Summary


def test_labels_my_lines_with_my_name():
    lines = [Line(0.0, "Me", "Hi."), Line(2.0, "Them", "Hey.")]

    assert transcript_text(lines, "Sam") == "[00:00:00] Sam: Hi.\n[00:00:02] Them: Hey."


def test_a_turn_split_into_paragraphs_reaches_the_model_as_one_line():
    lines = [Line(0.0, "Me", "First."), Line(40.0, "Me", "Second."), Line(50.0, "Them", "Yes.")]

    assert transcript_text(lines, "Sam") == "[00:00:00] Sam: First. Second.\n[00:00:50] Them: Yes."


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
