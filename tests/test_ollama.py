"""OllamaSummarizer against a fake Ollama API."""

import json
from datetime import datetime
from typing import Any

import pytest

from meeting_notes.meeting import Meeting
from meeting_notes.ollama import OllamaError, OllamaSummarizer, default_prompt
from meeting_notes.summary import Summary, SummaryError

MEETING = Meeting.new("Weekly Sync", datetime(2026, 10, 20, 14, 5))
GOOD = json.dumps(
    {"overview": "Planned the release.", "key_points": [], "decisions": [], "action_items": []}
)


def request_estimate(body: dict[str, Any]) -> int:
    """The documented conservative budget, checked against actual fake post bodies."""
    return (
        (len(json.dumps(body).encode("utf-8")) + 2) // 3 + 64 * (len(body["messages"]) + 1) + 4096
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
        assert body["options"]["num_predict"] == 4096
        assert request_estimate(body) <= body["options"]["num_ctx"]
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
    assert request["options"]["num_predict"] == 4096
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


def test_an_ordinary_english_transcript_still_fits_the_default_context():
    transcript = "We discussed the release plan and agreed to follow up next week. " * 1200
    ollama = FakeOllama(GOOD)

    summary = OllamaSummarizer("qwen3:30b", 32768, ollama, "Sam").summarize(MEETING, transcript)

    assert summary.overview == "Planned the release."
    [request] = ollama.requests
    assert sum(len(message["content"]) for message in request["messages"]) // 3 + 4096 < 32768


@pytest.mark.parametrize("room", [-1, 0, 1])
def test_checks_the_complete_request_at_the_context_boundary(room: int):
    meeting = Meeting.new('Planning "漢字"', datetime(2026, 12, 3, 14, 45), ("Zoë ☃",))
    transcript = '[00:00:33] Sam: Café, "release" and a new line.\nNext line.'
    probe = FakeOllama(GOOD)
    summarizer(probe).summarize(meeting, transcript)
    [body] = probe.requests
    # Both the probe adjustment and final size have four digits, so the size of the
    # context option stays constant while we set the boundary.
    body["options"]["num_ctx"] = 8192
    num_ctx = request_estimate(body) + room
    assert 1000 <= num_ctx < 10000
    ollama = FakeOllama(GOOD)

    if room < 0:
        with pytest.raises(OllamaError, match="Nothing was sent for this attempt"):
            summarizer(ollama, num_ctx=num_ctx).summarize(meeting, transcript)
        assert ollama.requests == []
    else:
        summarizer(ollama, num_ctx=num_ctx).summarize(meeting, transcript)
        assert len(ollama.requests) == 1


@pytest.mark.parametrize("field", ["title", "attendees", "prompt", "model", "transcript", "schema"])
def test_counts_unicode_in_every_part_of_the_request(field: str, monkeypatch: pytest.MonkeyPatch):
    text = "é☃🙌" * 1000
    meeting = Meeting.new(
        text if field == "title" else "Planning",
        datetime(2026, 12, 3, 14, 45),
        (text,) if field == "attendees" else (),
    )
    if field == "schema":
        schema = Summary.model_json_schema()
        schema["description"] = text
        monkeypatch.setattr(Summary, "model_json_schema", lambda: schema)
    ollama = FakeOllama(GOOD)
    model = OllamaSummarizer(
        text if field == "model" else "qwen3:30b",
        8192,
        ollama,
        "Sam",
        prompt=text if field == "prompt" else "Summarize.",
    )

    with pytest.raises(OllamaError, match="including schema, history and reply"):
        model.summarize(meeting, text if field == "transcript" else "Hello.")

    assert ollama.requests == []


@pytest.mark.parametrize("malformed", ["☃" * 2000, json.dumps({"overview": "x" * 14000})])
def test_refuses_an_oversized_json_repair_without_a_second_post(malformed: str):
    ollama = FakeOllama(malformed, GOOD)

    with pytest.raises(OllamaError, match="summary request is too long.*Nothing was sent"):
        summarizer(ollama, num_ctx=8192).summarize(MEETING, "Hello.")

    assert len(ollama.requests) == 1


def test_fails_when_the_reply_was_cut_off():
    ollama = FakeOllama(GOOD, done_reason="length")

    with pytest.raises(OllamaError, match="context limit.*generation limit") as error:
        summarizer(ollama).summarize(MEETING, "transcript")
    assert "32768 tokens" in str(error.value)
    assert "4096 tokens, including thinking" in str(error.value)
    assert "Raising MEETING_NOTES_NUM_CTX does not raise the generation limit" in str(error.value)
    assert len(ollama.requests) == 1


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


def test_keeps_the_first_summary_if_numeric_correction_cannot_fit():
    point = "$30,000 support. " + "Planned the release. " * 1000
    ollama = FakeOllama(with_key_point(point), GOOD)

    summary = summarizer(ollama, num_ctx=8192).summarize(MEETING, TOTAL_AND_BUILD)

    assert summary.key_points == [point]
    assert len(ollama.requests) == 1


def test_keeps_the_first_summary_if_the_corrections_json_repair_cannot_fit():
    point = "$30,000 support."
    ollama = FakeOllama(with_key_point(point), "☃" * 2000, GOOD)

    summary = summarizer(ollama, num_ctx=8192).summarize(MEETING, TOTAL_AND_BUILD)

    assert summary.key_points == [point]
    assert len(ollama.requests) == 2


@pytest.mark.parametrize("think", [False, True])
def test_each_json_and_numeric_retry_fits_the_budget_with_the_same_generation_cap(think: bool):
    point = "$30,000 support."
    ollama = FakeOllama("not json: ☃", with_key_point(point), "not json: 🙌", GOOD)
    model = OllamaSummarizer("qwen3:30b", 8192, ollama, "Zoë", prompt="Summarize.", think=think)

    summary = model.summarize(MEETING, TOTAL_AND_BUILD)

    assert summary.overview == "Planned the release."
    assert [len(body["messages"]) for body in ollama.requests] == [2, 4, 4, 6]
    assert all(body["think"] is think for body in ollama.requests)
    assert ollama.requests[1]["messages"][2]["content"] == "not json: ☃"
    correction = ollama.requests[3]["messages"]
    assert correction[2]["content"] == with_key_point(point)
    assert "Nobody said these numbers: $30,000" in correction[3]["content"]
    assert correction[4]["content"] == "not json: 🙌"
    assert "Invalid JSON" in correction[5]["content"]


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


@pytest.mark.parametrize(
    ("speech", "point"),
    [
        ("Seventy point five hours.", "70.5 hours."),
        ("Seventy point zero five six hours.", "70.056 hours."),
        ("One point five million dollars.", "$1,500,000."),
    ],
)
def test_keeps_a_spoken_decimal_without_requesting_a_correction(speech: str, point: str):
    ollama = FakeOllama(with_key_point(point), GOOD)

    result = summarizer(ollama).summarize(MEETING, f"[00:00:33] Sam: {speech}")

    assert result.key_points == [point]
    assert len(ollama.requests) == 1
    assert ollama.replies == [GOOD]


@pytest.mark.parametrize(
    "speech",
    ["Seventy point fifty five hours.", "Seventy point\n[00:00:34] Them: five hours."],
)
def test_still_corrects_a_decimal_without_spoken_evidence(speech: str):
    ollama = FakeOllama(with_key_point("70.5 hours."), GOOD)

    result = summarizer(ollama).summarize(MEETING, f"[00:00:33] Sam: {speech}")

    assert result.overview == "Planned the release."
    assert len(ollama.requests) == 2
    assert "Nobody said these numbers: 70.5." in ollama.requests[1]["messages"][-1]["content"]


@pytest.mark.parametrize("integer", ["seventy", "70"])
@pytest.mark.parametrize("fraction", ["five6", "five oh", "five oh six"])
def test_corrects_a_decimal_from_a_malformed_fraction_prefix(integer: str, fraction: str):
    ollama = FakeOllama(with_key_point("70.5 hours."), GOOD)

    result = summarizer(ollama).summarize(
        MEETING, f"[00:00:33] Sam: {integer} point {fraction} hours."
    )

    assert result.overview == "Planned the release."
    assert len(ollama.requests) == 2
    assert "Nobody said these numbers: 70.5." in ollama.requests[1]["messages"][-1]["content"]
