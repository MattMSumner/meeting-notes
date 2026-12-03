"""OllamaSummarizer against a fake Ollama API."""

import json
from datetime import datetime
from typing import Any

import pytest

from meeting_notes.meeting import Meeting
from meeting_notes.ollama import OllamaError, OllamaSummarizer, default_prompt
from meeting_notes.summary import SummaryError

MEETING = Meeting.new("Weekly Sync", datetime(2026, 10, 20, 14, 5))
GOOD = json.dumps(
    {"overview": "Planned the release.", "key_points": [], "decisions": [], "action_items": []}
)


class FakeOllama:
    """Replies to /api/chat with each canned message content in turn."""

    def __init__(self, *replies: str, prompt_eval_count: int = 1000, done_reason: str = "stop"):
        self.replies = list(replies)
        self.prompt_eval_count = prompt_eval_count
        self.done_reason = done_reason
        self.requests: list[dict[str, Any]] = []

    def __call__(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        assert path == "/api/chat"
        self.requests.append(body)
        return {
            "message": {"role": "assistant", "content": self.replies.pop(0)},
            "done_reason": self.done_reason,
            "prompt_eval_count": self.prompt_eval_count,
            "eval_count": 200,
        }


def summarizer(ollama: FakeOllama, num_ctx: int = 32768) -> OllamaSummarizer:
    return OllamaSummarizer("qwen3:30b", num_ctx, ollama, "Sam", prompt="Summarize for {name}.")


def test_sends_the_transcript_with_an_explicit_context_size_and_schema():
    ollama = FakeOllama(GOOD)

    summary = summarizer(ollama).summarize(MEETING, "[00:00:00] Me: Hi.")

    assert summary.overview == "Planned the release."
    [request] = ollama.requests
    assert request["model"] == "qwen3:30b"
    assert request["options"]["num_ctx"] == 32768
    assert request["stream"] is False
    assert request["think"] is True
    assert request["format"]["required"] == ["overview", "key_points", "decisions", "action_items"]
    system, user = request["messages"]
    assert system == {"role": "system", "content": "Summarize for Sam."}
    assert "Meeting: Weekly Sync" in user["content"]
    assert user["content"].endswith("[00:00:00] Me: Hi.")


def test_retries_once_after_a_malformed_reply_saying_what_was_wrong():
    ollama = FakeOllama("not json", GOOD)

    summary = summarizer(ollama).summarize(MEETING, "transcript")

    assert summary.overview == "Planned the release."
    retry = ollama.requests[1]["messages"]
    assert retry[2] == {"role": "assistant", "content": "not json"}
    assert "Invalid JSON" in retry[3]["content"]


def test_gives_a_readable_error_after_two_malformed_replies():
    ollama = FakeOllama("not json", "still not json")

    with pytest.raises(SummaryError, match="wasn't valid JSON"):
        summarizer(ollama).summarize(MEETING, "transcript")
    assert len(ollama.requests) == 2


def test_refuses_a_transcript_too_long_for_the_context_without_sending_it():
    ollama = FakeOllama(GOOD)

    with pytest.raises(OllamaError, match="MEETING_NOTES_NUM_CTX to at least"):
        summarizer(ollama, num_ctx=8192).summarize(MEETING, "word " * 4000)
    assert ollama.requests == []


def test_fails_when_the_reply_was_cut_off():
    ollama = FakeOllama(GOOD, done_reason="length")

    with pytest.raises(OllamaError, match="ran out of context"):
        summarizer(ollama).summarize(MEETING, "transcript")


def test_a_reply_without_a_message_is_a_readable_error():
    def post(path: str, body: dict[str, Any]) -> dict[str, Any]:
        return {"error": "something odd"}

    with pytest.raises(OllamaError, match="no message"):
        OllamaSummarizer("m", 32768, post, "Sam", prompt="p").summarize(MEETING, "transcript")


def test_the_default_prompt_ships_with_the_package():
    assert '"action_items"' in default_prompt()
    assert "{name}" in default_prompt()


def test_tells_the_model_who_else_was_invited():
    ollama = FakeOllama(GOOD)
    meeting = Meeting.new("Weekly Sync", datetime(2026, 10, 20, 14, 5), ("Alex Doe", "Kim"))

    summarizer(ollama).summarize(meeting, "transcript")

    assert "Others invited: Alex Doe, Kim\n" in ollama.requests[0]["messages"][1]["content"]


def with_key_point(point: str) -> str:
    return json.dumps(
        {
            "overview": "Priced the project.",
            "key_points": [point],
            "decisions": [],
            "action_items": [],
        }
    )


TOTAL_AND_BUILD = (
    "[00:00:15] Sam: A hundred and twenty thousand all in, ninety thousand for the build."
)


def test_a_summary_with_only_numbers_that_were_said_is_kept():
    ollama = FakeOllama(with_key_point("$120,000 total, $90,000 build."))

    summarizer(ollama).summarize(MEETING, TOTAL_AND_BUILD)

    assert len(ollama.requests) == 1


def test_retries_once_naming_numbers_nobody_said():
    ollama = FakeOllama(
        with_key_point("$120,000 total: $90,000 build, $30,000 support."),
        with_key_point("$120,000 total, $90,000 build."),
    )

    summary = summarizer(ollama).summarize(MEETING, TOTAL_AND_BUILD)

    assert summary.key_points == ["$120,000 total, $90,000 build."]
    retry = ollama.requests[1]["messages"]
    assert "Nobody said these numbers: $30,000." in retry[3]["content"]


def test_keeps_the_first_summary_if_the_retry_is_no_better():
    first = with_key_point("$120,000 total: $90,000 build, $30,000 support.")
    ollama = FakeOllama(first, with_key_point("$120,000 total: $90,000 build, $35,000 support."))

    summary = summarizer(ollama).summarize(MEETING, TOTAL_AND_BUILD)

    assert summary.key_points == ["$120,000 total: $90,000 build, $30,000 support."]


def test_keeps_the_first_summary_if_the_retry_is_malformed():
    first = with_key_point("$120,000 total: $90,000 build, $30,000 support.")
    ollama = FakeOllama(first, "not json", "still not json")

    summary = summarizer(ollama).summarize(MEETING, TOTAL_AND_BUILD)

    assert summary.key_points == ["$120,000 total: $90,000 build, $30,000 support."]


@pytest.mark.parametrize("point", ["2026 releases.", "45 minutes.", "$70 total.", "90 people."])
def test_metadata_cannot_suppress_numeric_correction(point: str):
    meeting = Meeting.new("Budget 70", datetime(2026, 12, 3, 14, 45), ("Agent 90",))
    ollama = FakeOllama(with_key_point(point), GOOD)

    result = summarizer(ollama).summarize(meeting, "[00:00:33] Sam: Hello.")

    assert result.overview == "Planned the release."
    assert len(ollama.requests) == 2
    context = ollama.requests[0]["messages"][1]["content"]
    assert "Meeting: Budget 70\n" in context
    assert "2026-12-03 14:45\n" in context
    assert "Others invited: Agent 90\n" in context
    assert "Nobody said these numbers:" in ollama.requests[1]["messages"][-1]["content"]


def test_retry_selection_counts_metadata_numbers_as_unsaid():
    meeting = Meeting.new("Budget 70", datetime(2026, 12, 3, 14, 45), ("Agent 90",))
    first = "99 people."
    ollama = FakeOllama(with_key_point(first), with_key_point("2026 releases, 45 minutes."))

    result = summarizer(ollama).summarize(meeting, "[00:00:33] Sam: Hello.")

    assert result.key_points == [first]
    assert len(ollama.requests) == 2


def test_metadata_numbers_are_valid_when_also_spoken():
    meeting = Meeting.new("Budget 70", datetime(2026, 12, 3, 14, 45), ("Agent 90",))
    point = "2026 releases, 45 minutes, $70 total, 90 people."
    ollama = FakeOllama(with_key_point(point))

    result = summarizer(ollama).summarize(
        meeting,
        "[00:00:33] Sam: In 2026, forty five minutes, seventy dollars and ninety people.",
    )

    assert result.key_points == [point]
    assert len(ollama.requests) == 1


@pytest.mark.parametrize(
    ("speech", "correct", "invented"),
    [
        ("$100,000-1.5M", "$100,000-$1,500,000", "$100 billion"),
        ("$500-2k", "$500-$2,000", "$500k"),
        ("eight hundred to two thousand", "$800-$2,000", "$800k"),
    ],
)
def test_corrects_an_inflated_range_endpoint(speech: str, correct: str, invented: str):
    ollama = FakeOllama(with_key_point(invented), with_key_point(correct))

    result = summarizer(ollama).summarize(MEETING, f"[00:00:33] Sam: {speech}.")

    assert result.key_points == [correct]
    assert len(ollama.requests) == 2
    assert (
        f"Nobody said these numbers: {invented}." in (ollama.requests[1]["messages"][-1]["content"])
    )


@pytest.mark.parametrize(
    ("speech", "correct"),
    [
        ("$100,000-1.5M", "$100,000-$1,500,000"),
        ("$500-2k", "$500-$2,000"),
        ("eight hundred to two thousand", "$800-$2,000"),
        ("$80-90k", "$80,000-$90,000"),
        ("eighty to ninety thousand", "$80,000-$90,000"),
    ],
)
def test_keeps_a_correct_expanded_range_without_correction(speech: str, correct: str):
    ollama = FakeOllama(with_key_point(correct))

    result = summarizer(ollama).summarize(MEETING, f"[00:00:33] Sam: {speech}.")

    assert result.key_points == [correct]
    assert len(ollama.requests) == 1
