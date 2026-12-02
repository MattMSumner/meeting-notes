import json
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from typing import Any

import pytest

from . import decision_review as review
from . import work_review as work
from .model import Snapshot


def snapshot() -> Snapshot:
    return Snapshot(
        "Synthetic agreement",
        "2026-12-02T09:00:00-05:00",
        ("Alex",),
        "Sam",
        "[00:00:00] Sam: Shall we release Friday?  \n\n  Keep indentation.\n"
        "[00:00:05] Alex: Yes, agreed.\n"
        "[00:00:10] Sam: Only if the checks pass; not before finance signs off.\n"
        "[00:00:15] Alex: We withdraw that agreement.\n",
        "  My original account.\n\n\tRelease Monday?\n",
    )


def packet() -> review.Prepared:
    return review.prepare(snapshot(), "offline-host")


def decode(selections: Any) -> review.Result:
    return review.decode(packet(), json.dumps({"selections": selections}))


def test_payload_has_only_complete_speech_and_strict_role_schema() -> None:
    prepared = packet()
    payload = prepared.payload()
    assert set(payload) == {"messages", "format"}
    data = json.loads(payload["messages"][1]["content"])
    assert set(data) == {"meeting", "speech"}
    assert [s["text"] for s in data["speech"]] == [
        s.text for s in snapshot().sources if s.kind == "transcript"
    ]
    assert snapshot().handwritten_text not in json.dumps(data)
    schema = payload["format"]
    assert schema["additionalProperties"] is False
    selection = schema["properties"]["selections"]["items"]
    assert selection["additionalProperties"] is False
    assert selection["required"] == ["agreement", "context"]
    assert selection["properties"]["agreement"] == {
        "type": "string",
        "enum": ["T1", "T2", "T3", "T4"],
    }
    assert selection["properties"]["context"]["items"] == selection["properties"]["agreement"]
    for concept in (
        "unilateral",
        "fact-only",
        "without acceptance",
        "bare acknowledgment",
        "elliptical",
        "later conditions",
        "withdrawals",
        "currentness",
        "keywords",
        "writing",
    ):
        assert concept in review.PROMPT
    payload["messages"][0]["content"] = "changed"
    assert prepared.payload() != payload


@pytest.mark.parametrize(
    "content",
    [
        "",
        "{",
        "[]",
        "null",
        "{}",
        '```json\n{"selections":[]}\n```',
        '{"selections":[],"selections":[]}',
        '{"selections":NaN}',
        '{"selections":Infinity}',
        '{"selections":-Infinity}',
        '{"selections":null}',
        '{"selections":{}}',
        '{"selections":true}',
        '{"items":[{"text":"Tag the release Friday","sources":["T1"]}]}',
        '{"selections":["T2"]}',
        '{"selections":[[]]}',
        '{"selections":[{"agreement":"T2"}]}',
        '{"selections":[{"agreement":"T2","context":null}]}',
        '{"selections":[{"agreement":"T2","context":"T1"}]}',
        '{"selections":[{"agreement":["T2"],"context":[]}]}',
        '{"selections":[{"agreement":true,"context":[]}]}',
        '{"selections":[{"agreement":1,"context":[]}]}',
        '{"selections":[{"agreement":"N1","context":[]}]}',
        '{"selections":[{"agreement":"T99","context":[]}]}',
        '{"selections":[{"agreement":"T2","context":["N1"]}]}',
        '{"selections":[{"agreement":"T2","context":["T99"]}]}',
        '{"selections":[{"agreement":"T2","context":["T2"]}]}',
        '{"selections":[{"agreement":"T2","context":[false]}]}',
        '{"selections":[{"agreement":"T2","context":[1.0]}]}',
        '{"selections":[{"agreement":"T2","context":[],"agreement":"T3"}]}',
        '{"selections":[{"agreement":"T2","context":[]},{"agreement":"T2","context":["T1"]}]}',
        '{"selections":[{"agreement":"T2","context":[]},{"agreement":"T2","context":[]},{"agreement":"T2","context":["N1"]}]}',
        '{"selections":[{"agreement":"T2","context":["T1","T1",false]}]}',
        '{"selections":[]} trailing',
        r'{"selections":[{"agreement":"T2","context":["\ud800"]}]}',
    ],
)
def test_invalid_complete_content_is_never_accepted_or_salvaged(content: str) -> None:
    for route in (review.decode, review.host_incomplete):
        with pytest.raises((ValueError, TypeError)):
            route(packet(), content)


@pytest.mark.parametrize(
    "extra",
    [
        "quote",
        "text",
        "title",
        "owner",
        "date",
        "state",
        "snapshot_id",
        "generation_id",
        "confidence",
        "notice",
    ],
)
def test_no_model_prose_or_host_fields_are_allowed(extra: str) -> None:
    row = {"agreement": "T2", "context": ["T1"]}
    for value in (
        {"selections": [row], extra: "generated"},
        {"selections": [{**row, extra: "generated"}]},
    ):
        with pytest.raises(ValueError):
            review.decode(packet(), json.dumps(value))


def test_only_mechanical_canonicalization_preserves_anchor_and_context_roles() -> None:
    result = decode(
        [
            {"agreement": "T4", "context": ["T3", "T2", "T2"]},
            {"agreement": "T2", "context": ["T4", "T1", "T3", "T1"]},
            {"agreement": "T4", "context": ["T2", "T3"]},
        ]
    )
    assert [(s.agreement, s.context) for s in result.selections] == [
        ("T2", ("T1", "T3", "T4")),
        ("T4", ("T2", "T3")),
    ]
    rendered = review.render_result(result)
    first = rendered.split("### Passage 1")[1].split("### Passage 2")[0]
    assert (
        first.index("Shall we")
        < first.index("Yes, agreed")
        < first.index("Only if")
        < first.index("withdraw")
    )
    assert first.count("**Selected agreement turn**") == 1
    assert first.count("**Context turn**") == 3
    assert first.index("**Selected agreement turn**") < first.index("Yes, agreed")


def test_literal_source_fences_multiline_whitespace_and_writing_are_preserved() -> None:
    saved = replace(
        snapshot(),
        title="Unsafe\n## injected <script>",
        my_name="Sam\n## injected",
        transcript="[00:00:00] <script>[[Sam]]: ```\n  Original text.  \n\n````\n<script>\n",
    )
    result = review.decode(
        review.prepare(saved, "offline"), '{"selections":[{"agreement":"T1","context":[]}]}'
    )
    rendered = review.render_result(result)
    assert "\n## injected" not in rendered
    assert "&lt;script&gt;\\[\\[Sam\\]\\]" in rendered
    assert "`````text\n```\n  Original text.  \n\n````\n<script>\n`````" in rendered
    assert rendered.count(saved.handwritten_text) == 1
    before, writing = rendered.split("## Original handwritten notes")
    assert saved.handwritten_text not in before and saved.handwritten_text in writing
    assert "Written by Sam" in writing
    assert "Original handwritten notes" not in review.render_section(result)


def test_empty_unavailable_incomplete_and_writing_only_are_distinct() -> None:
    empty = review.decode(packet(), '{"selections":[]}')
    incomplete = review.host_incomplete(
        packet(), '{"selections":[{"agreement":"T2","context":["T1"]}]}'
    )
    unavailable = review.host_unavailable(packet())
    for result in (empty, incomplete, unavailable):
        assert result.snapshot == snapshot()
        assert review.loads(review.dumps(result)) == result
        assert review.render_result(result).count(snapshot().handwritten_text) == 1
    assert empty.state == "draft" and not empty.selections
    assert "No passages selected" in review.render_result(empty)
    assert "does not establish absence of agreements" in review.render_result(empty)
    assert "Incomplete selection" not in review.render_result(empty)
    assert "**Incomplete selection.**" in review.render_result(incomplete)
    assert "**Selection unavailable.**" in review.render_result(unavailable)
    assert not unavailable.selections
    with pytest.raises(ValueError):
        replace(incomplete, state="unavailable")


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", "Changed"),
        ("started_at", "2026-12-03T09:00:00-05:00"),
        ("attendees", ("Other",)),
        ("my_name", "Other"),
        ("handwritten_text", "Other writing"),
        ("transcript", "[00:00:00] Sam: Other speech."),
    ],
)
def test_complete_snapshot_fields_bind_every_selection(field: str, value: Any) -> None:
    original = decode([{"agreement": "T2", "context": ["T1"]}])
    changed = replace(snapshot(), **{field: value})
    with pytest.raises(ValueError):
        replace(packet(), snapshot=changed, snapshot_id=changed.snapshot_id)
    fresh = review.decode(review.prepare(changed, "offline-host"), '{"selections":[]}')
    with pytest.raises(ValueError):
        replace(fresh, selections=original.selections)


def test_generation_roles_payload_content_and_work_forgery_fail_at_boundaries() -> None:
    result = decode([{"agreement": "T2", "context": ["T1"]}])
    for change in (
        {"agreement": "T1", "context": ("T2",)},
        {"context": ("T3",)},
        {"prepared_binding": "other"},
    ):
        with pytest.raises(ValueError):
            replace(result.selections[0], **change)
    with pytest.raises(ValueError):
        replace(packet(), generation_id="other")
    with pytest.raises(ValueError):
        replace(packet(), payload_json='{"messages":[]}')
    other = review.decode(review.prepare(snapshot(), "other"), '{"selections":[]}')
    with pytest.raises(ValueError):
        replace(other, selections=result.selections)
    with pytest.raises(TypeError):
        review.render_result(work.decode(work.prepare(snapshot(), "offline-host"), '{"groups":[]}'))  # type: ignore[arg-type]
    with pytest.raises(FrozenInstanceError):
        attribute = "agreement"
        setattr(result.selections[0], attribute, "T1")
    object.__setattr__(result.selections[0], "agreement", "T1")
    for boundary in (review.render_result, review.dumps):
        with pytest.raises(ValueError):
            boundary(result)
    forged = decode([{"agreement": "T2", "context": []}])
    object.__setattr__(forged.snapshot, "handwritten_text", "forged")
    with pytest.raises(ValueError):
        forged.validate()


@pytest.mark.parametrize(
    "field", ["title", "started_at", "my_name", "transcript", "handwritten_text", "attendees"]
)
def test_unencodable_unicode_is_rejected_even_outside_selection_payload(field: str) -> None:
    saved = snapshot()
    value = ("\ud800",) if field == "attendees" else getattr(saved, field) + "\ud800"
    with pytest.raises(UnicodeError):
        review.prepare(replace(saved, **{field: value}), "offline")


@pytest.mark.parametrize("generation", ["", "  ", "\ud800", True, 1, None])
def test_host_generation_is_a_nonblank_encodable_string(generation: Any) -> None:
    with pytest.raises((TypeError, ValueError)):
        review.prepare(snapshot(), generation)


def test_strict_versioned_records_reject_changed_fields_kinds_types_and_duplicates() -> None:
    prepared = packet()
    result = decode([{"agreement": "T2", "context": ["T1"]}])
    assert review.prepared_loads(review.prepared_dumps(prepared)) == prepared
    assert review.loads(review.dumps(result)) == result
    for dump, load, record in (
        (review.prepared_dumps, review.prepared_loads, prepared),
        (review.dumps, review.loads, result),
    ):
        raw = json.loads(dump(record))  # type: ignore[arg-type]
        for change in (
            {"version": True},
            {"version": 2},
            {"kind": "work-result"},
            {"extra": 1},
            {"binding": "forged"},
        ):
            with pytest.raises((ValueError, TypeError)):
                load(json.dumps({**raw, **change}))
        with pytest.raises(ValueError):
            load('{"version":1,' + dump(record)[1:])  # type: ignore[arg-type]
    raw = json.loads(review.dumps(result))
    raw["selections"][0]["extra"] = "prose"
    with pytest.raises(ValueError):
        review.loads(json.dumps(raw))


def test_structurally_legal_wrong_anchor_and_omitted_context_remain_unverified() -> None:
    for anchor in ("T1", "T3", "T4"):
        result = decode([{"agreement": anchor, "context": []}])
        assert result.state == "draft"
        assert "UNVERIFIED" in review.render_result(result)
        assert result.selections[0].agreement == anchor
        assert "confirmed decisions" in review.render_result(result)
    # Structural provenance cannot grade whether a proposal or withdrawal is an agreement.


def test_pure_api_does_not_read_files(monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Unexpected IO")

    monkeypatch.setattr(Path, "read_text", unexpected)
    monkeypatch.setattr(Path, "read_bytes", unexpected)
    monkeypatch.setattr("builtins.open", unexpected)
    result = review.decode(packet(), '{"selections":[{"agreement":"T2","context":["T1"]}]}')
    assert review.render_result(review.loads(review.dumps(result)))
