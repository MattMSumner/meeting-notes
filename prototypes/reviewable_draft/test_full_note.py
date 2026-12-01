import json
from dataclasses import replace
from typing import Any

import pytest

from . import full_note as full
from . import work_review as review
from .model import Item, Section, Snapshot


def snapshot(writing: str = "  Personal writing.  \r\n\r\n\tKeep exactly.\n") -> Snapshot:
    return Snapshot(
        "Synthetic full note",
        "2026-12-01T09:00:00-05:00",
        ("Them",),
        "Sam",
        "[00:00:00] Sam: I will review and send.  \n\n  Preserve indentation.\n"
        "[00:00:05] Sam: I will not review.\n"
        "[00:00:10] Them: Sending is not before Friday, unless finance objects.\n",
        writing,
    )


def note(generation: str = "authored-test", saved: Snapshot | None = None) -> full.FullNote:
    saved = snapshot() if saved is None else saved
    return full.assemble(
        saved,
        generation,
        full.prose(
            saved,
            generation,
            "summary",
            '{"items":[{"text":"A review was withdrawn.","sources":["T1","T2"]}]}',
        ),
        full.prose(saved, generation, "decisions", '{"items":[]}'),
        review.decode(review.prepare(saved, generation), '{"groups":[["T1","T2","T3"]]}'),
    )


def test_complete_roundtrip_preserves_all_records_and_whitespace() -> None:
    original = note()
    restored = full.loads(full.dumps(original))
    assert restored == original
    assert full.dumps(restored) == full.dumps(original)
    assert full.render(restored) == full.render(original)
    assert restored.snapshot.handwritten_text == snapshot().handwritten_text
    assert not restored.incomplete


@pytest.mark.parametrize("writing", ["", " ", "\n\n", "\r\n\t", "literal ``` fence\n````\n"])
def test_original_writing_is_separate_exact_and_copied_once(writing: str) -> None:
    result = note(saved=snapshot(writing))
    text = full.render(result)
    assert text.count("## Original handwritten notes") == 1
    before, after = text.split("## Original handwritten notes")
    assert "Written by Sam; kept as supplied." in after
    if writing:
        assert writing in after
        if writing.strip():
            assert writing not in before
            assert text.count(writing) == 1
    else:
        assert "No handwritten notes." in after
    assert full.loads(full.dumps(result)).snapshot.handwritten_text == writing


def test_work_preserves_complete_original_withdrawal_and_full_timing() -> None:
    result = note()
    text = full.render(result).split("## Work passages")[1].split("## Source excerpts")[0]
    for source in result.snapshot.sources:
        if source.kind == "transcript":
            assert source.text in text
            assert f"Spoken by {source.speaker} at" in text
    assert "not before Friday, unless finance objects." in text
    assert "T1" not in text
    assert result.generation_id not in full.render(result)
    assert result.snapshot.snapshot_id not in full.render(result)
    assert "- [ ]" not in full.render(result)


@pytest.mark.parametrize("kind", ["summary", "decisions"])
def test_unavailable_optional_prose_keeps_work_other_prose_and_writing(
    kind: full.ProseKind,
) -> None:
    original = note()
    failed = full.unavailable(original.snapshot, original.generation_id, kind, ("T1",))
    result = full.assemble(
        original.snapshot,
        original.generation_id,
        failed if kind == "summary" else original.summary,
        failed if kind == "decisions" else original.decisions,
        original.work,
    )
    assert result.incomplete
    text = full.render(full.loads(full.dumps(result)))
    assert "**Incomplete draft.**" in text and "**Unavailable — review required**" in text
    assert "I will not review." in text and result.snapshot.handwritten_text in text
    assert result.work == original.work
    assert not failed.items


@pytest.mark.parametrize("state", ["incomplete", "unavailable"])
def test_host_work_outcomes_keep_independent_prose(state: review.State) -> None:
    original = note()
    packet = review.prepare(original.snapshot, original.generation_id)
    work = (
        review.host_incomplete(packet, '{"groups":[["T3"]]}')
        if state == "incomplete"
        else review.host_unavailable(packet)
    )
    result = full.assemble(
        original.snapshot, original.generation_id, original.summary, original.decisions, work
    )
    assert result.incomplete
    text = full.render(result)
    assert "**Incomplete draft.**" in text and "A review was withdrawn" in text
    assert original.snapshot.handwritten_text in text
    assert full.loads(full.dumps(result)) == result


def test_empty_selection_does_not_claim_absence_of_work() -> None:
    original = note()
    work = review.decode(review.prepare(original.snapshot, original.generation_id), '{"groups":[]}')
    result = full.assemble(
        original.snapshot, original.generation_id, original.summary, original.decisions, work
    )
    assert "No passages selected. This does not establish absence of work." in full.render(result)
    assert not result.incomplete


def ambiguous_prose(original: full.FullNote, kind: full.ProseKind) -> Section:
    return replace(
        original.summary if kind == "summary" else original.decisions,
        state="needs_review",
        items=(Item("The timing statement includes a finance exception.", ("T3",)),),
        notice="The scope of the finance exception needs review.",
        review_sources=("T1", "T3"),
    )


@pytest.mark.parametrize("kind", ["summary", "decisions"])
def test_available_prose_ambiguity_keeps_notice_and_context_without_incomplete_banner(
    kind: full.ProseKind,
) -> None:
    original = note()
    section = ambiguous_prose(original, kind)
    result = full.assemble(
        original.snapshot,
        original.generation_id,
        section if kind == "summary" else original.summary,
        section if kind == "decisions" else original.decisions,
        original.work,
    )
    restored = full.loads(full.dumps(result))
    assert restored == result
    saved_section = restored.summary if kind == "summary" else restored.decisions
    assert saved_section == section
    assert saved_section.notice == section.notice
    assert saved_section.review_sources == ("T1", "T3")
    assert saved_section.items == section.items
    assert not result.incomplete and not restored.incomplete
    text = full.render(restored)
    assert "**Needs review — review required**" in text
    assert "Incomplete" not in text
    assert section.notice.removesuffix(".") in text
    assert section.items[0].text.removesuffix(".") in text
    assert "Context to review: Sources:" in text
    assert "Sending is not before Friday, unless finance objects." in text
    assert text.count(original.snapshot.handwritten_text) == 1
    assert restored.work == original.work


@pytest.mark.parametrize("kind", ["summary", "decisions"])
@pytest.mark.parametrize("failure", ["other_prose", "incomplete_work", "unavailable_work"])
def test_ambiguity_survives_an_independent_failure_with_incomplete_banner(
    kind: full.ProseKind, failure: str
) -> None:
    original = note()
    section = ambiguous_prose(original, kind)
    summary = section if kind == "summary" else original.summary
    decisions = section if kind == "decisions" else original.decisions
    work = original.work
    if failure == "other_prose":
        if kind == "summary":
            decisions = full.unavailable(
                original.snapshot, original.generation_id, "decisions", ("T1",)
            )
        else:
            summary = full.unavailable(
                original.snapshot, original.generation_id, "summary", ("T1",)
            )
    else:
        packet = review.prepare(original.snapshot, original.generation_id)
        work = (
            review.host_incomplete(packet, '{"groups":[["T3"]]}')
            if failure == "incomplete_work"
            else review.host_unavailable(packet)
        )
    result = full.assemble(original.snapshot, original.generation_id, summary, decisions, work)
    restored = full.loads(full.dumps(result))
    assert restored == result and restored.incomplete
    saved_section = restored.summary if kind == "summary" else restored.decisions
    assert saved_section == section
    assert saved_section.state == "needs_review"
    assert saved_section.items == section.items
    assert saved_section.notice == section.notice
    assert saved_section.review_sources == ("T1", "T3")
    assert restored.snapshot.handwritten_text == original.snapshot.handwritten_text
    text = full.render(restored)
    assert "**Incomplete draft.**" in text
    assert "**Needs review — review required**" in text
    assert section.notice.removesuffix(".") in text
    assert section.items[0].text.removesuffix(".") in text
    assert text.count(original.snapshot.handwritten_text) == 1
    assert "Context to review: Sources:" in text
    if failure == "other_prose":
        assert restored.work == original.work
        assert "**Unavailable — review required**" in text
        assert "I will not review." in text
    else:
        assert restored.work == work
        notice = (
            "Incomplete selection"
            if failure == "incomplete_work"
            else "Passage selection unavailable"
        )
        assert notice in text


@pytest.mark.parametrize("part", ["summary", "decisions", "work"])
@pytest.mark.parametrize("change", ["generation", "writing", "transcript", "metadata"])
def test_mixed_generations_and_same_id_different_snapshots_fail(part: str, change: str) -> None:
    first = note()
    saved = first.snapshot
    if change == "writing":
        saved = replace(saved, handwritten_text="Different personal writing.")
    elif change == "transcript":
        saved = replace(saved, transcript=saved.transcript.replace("Friday", "Monday"))
    elif change == "metadata":
        saved = replace(saved, title="Different title")
    other = note("different-host" if change == "generation" else first.generation_id, saved)
    with pytest.raises(ValueError):
        full.assemble(
            first.snapshot,
            first.generation_id,
            other.summary if part == "summary" else first.summary,
            other.decisions if part == "decisions" else first.decisions,
            other.work if part == "work" else first.work,
        )


@pytest.mark.parametrize(
    "target,field,value",
    [
        ("summary", "notice", "Changed notice"),
        ("summary", "state", "needs_review"),
        ("summary", "review_sources", ("T3",)),
        ("summary", "items", (Item("Different prose", ("T1",)),)),
        ("item", "text", "Forged prose"),
        ("item", "sources", ("T3",)),
        ("work", "state", "incomplete"),
        ("group", "refs", ("T1",)),
        ("snapshot", "handwritten_text", "Changed writing"),
        ("snapshot", "transcript", "[00:00:00] Them: Changed speech.\n"),
        ("snapshot", "title", "Changed metadata"),
    ],
)
def test_frozen_nested_mutations_reject_at_render_and_serialization(
    target: str, field: str, value: object
) -> None:
    result = note()
    objects = {
        "summary": result.summary,
        "item": result.summary.items[0],
        "work": result.work,
        "group": result.work.groups[0],
        "snapshot": result.snapshot,
    }
    object.__setattr__(objects[target], field, value)
    for boundary in (full.render, full.dumps):
        with pytest.raises((ValueError, TypeError)):
            boundary(result)


def test_nested_group_from_another_generation_cannot_be_forged_into_work() -> None:
    result = note()
    other = note("other-host")
    object.__setattr__(result.work, "groups", other.work.groups)
    with pytest.raises(ValueError):
        full.dumps(result)


@pytest.mark.parametrize(
    "content",
    [
        "{",
        "null",
        "[]",
        "{}",
        '{"items":[],"state":"unavailable"}',
        '{"items":[],"items":[]}',
        '{"items":NaN}',
        '{"items":Infinity}',
        '{"items":1e999}',
        '{"items":null}',
        '{"items":{}}',
        '{"items":[{"text":"Claim","sources":["T1"],"owner":"Sam"}]}',
        '{"items":[{"text":"Claim","sources":["N1"]}]}',
        '{"items":[{"text":"Claim","sources":["T999"]}]}',
        '{"items":[{"text":true,"sources":["T1"]}]}',
        '{"items":[{"text":"Claim","sources":"T1"}]}',
        '{"items":[{"text":"Claim","sources":["T1","T1"]}]}',
        '{"items":[{"text":"Claim","text":"Changed","sources":["T1"]}]}',
        '{"items":[{"text":"Claim","sources":[]}]}',
    ],
)
def test_invalid_prose_never_salvages_a_claim_or_becomes_unavailable(content: str) -> None:
    with pytest.raises((ValueError, TypeError)):
        full.prose(snapshot(), "host", "summary", content)


@pytest.mark.parametrize(
    "path",
    [
        (),
        ("snapshot",),
        ("summary",),
        ("decisions",),
        ("work",),
        ("summary", "items", 0),
        ("work", "groups", 0),
    ],
)
@pytest.mark.parametrize("mode", ["missing", "unknown", "wrong_type"])
def test_json_roundtrip_rejects_unknown_missing_and_wrong_nested_fields(
    path: tuple[str | int, ...], mode: str
) -> None:
    data: Any = json.loads(full.dumps(note()))
    target = data
    for key in path:
        target = target[key]
    key = next(iter(target))
    if mode == "missing":
        del target[key]
    elif mode == "unknown":
        target["unexpected"] = "extra"
    else:
        target[key] = False
    with pytest.raises((TypeError, ValueError)):
        full.loads(json.dumps(data))


@pytest.mark.parametrize("value", [True, 1.0, "1", None, 2])
def test_json_version_is_strict(value: object) -> None:
    data = json.loads(full.dumps(note()))
    data["version"] = value
    with pytest.raises(ValueError):
        full.loads(json.dumps(data))


def test_json_duplicate_keys_nonfinite_missing_writing_and_stale_binding_fail() -> None:
    content = full.dumps(note())
    for changed in (
        content.replace('"version": 1', '"version": 1, "version": 1'),
        content.replace('"text": "A review was withdrawn."', '"text": NaN'),
        content.replace('"text": "A review was withdrawn."', '"text": 1e999'),
        content.replace("A review was withdrawn.", "A different claim."),
    ):
        with pytest.raises((ValueError, TypeError)):
            full.loads(changed)
    data = json.loads(content)
    del data["snapshot"]["handwritten_text"]
    with pytest.raises(ValueError):
        full.loads(json.dumps(data))


def test_inline_markup_is_escaped_and_source_fences_cannot_escape() -> None:
    saved = replace(
        snapshot("```\n- [ ] personal task\n````\n"),
        title="<script>\n# [[link]]",
        transcript="[00:00:00] Sam: ```\n- [ ] literal source\n````\n",
    )
    section = full.prose(
        saved, "markup", "summary", '{"items":[{"text":"- [ ] <tag>","sources":["T1"]}]}'
    )
    result = full.assemble(
        saved,
        "markup",
        section,
        full.prose(saved, "markup", "decisions", '{"items":[]}'),
        review.decode(review.prepare(saved, "markup"), '{"groups":[["T1"]]}'),
    )
    text = full.render(result)
    assert "<script>" not in text and "&lt;script&gt;" in text
    assert "\\- \\[ \\] &lt;tag&gt;" in text
    assert "`````text\n```\n- [ ] literal source\n````\n`````" in text


def test_binding_does_not_verify_source_meaning() -> None:
    original = note()
    wrong = Section(
        "summary",
        "draft",
        original.snapshot.snapshot_id,
        original.generation_id,
        (Item("An invented fact remains a semantic defect.", ("T1",)),),
    )
    result = full.assemble(
        original.snapshot, original.generation_id, wrong, original.decisions, original.work
    )
    assert full.loads(full.dumps(result)) == result
