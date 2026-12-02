"""Offline transport isolation, integrity gates and explicit archive publication."""

# pyright: reportPrivateUsage=false

import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from . import full_note as full
from . import full_note_generation as g
from . import full_note_workflow as w
from .full_note_store import Store
from .model import Section, Snapshot
from .test_full_note_generation import ROOT, event, line, raw, snapshot


class Fake:
    def __init__(self, replies: Sequence[bytes | BaseException] | None = None) -> None:
        self.calls: list[bytes] = []
        self.replies = [raw(kind) for kind in g.KINDS] if replies is None else replies

    def __call__(self, body: bytes) -> bytes:
        index = len(self.calls)
        self.calls.append(body)
        reply = self.replies[index]
        if isinstance(reply, BaseException):
            raise reply
        return reply


def generate(bundle: g.Prepared, fake: w.Transport) -> w.Result:
    return w.generate(bundle, fake, summary_failure_refs=("T2",), decisions_failure_refs=("T3",))


def inventory(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("unavailable", [(), (0,), (1,), (2,), (0, 1), (0, 2), (1, 2), (0, 1, 2)])
def test_complete_mixed_and_failed_three_section_workflows_keep_independent_results(
    unavailable: tuple[int, ...],
    tmp_path: Path,
) -> None:
    bundle = g.prepare(snapshot(), "offline-combination")
    replies = [
        line(event('{"groups":[]}' if kind == "work" else '{"items":[]}', done_reason="length"))
        if index in unavailable
        else raw(kind)
        for index, kind in enumerate(g.KINDS)
    ]
    fake = Fake(replies)
    result = generate(bundle, fake)
    assert fake.calls == [p.body for p in bundle.packets]
    assert len(fake.calls) == 3
    assert result.note.incomplete == bool(unavailable)
    for index, attempt in enumerate(result.attempts):
        assert attempt.packet == bundle.packets[index]
        assert attempt.raw == replies[index]
        assert attempt.raw_sha256 == g._hash(replies[index])
        assert attempt.outcome.state == ("unavailable" if index in unavailable else "draft")
        if index in unavailable:
            assert attempt.failure is not None and attempt.failure.stage == "decode"
            if index == 2:
                assert not result.note.work.groups
            else:
                assert not (result.note.summary if index == 0 else result.note.decisions).items
        else:
            assert attempt.outcome == g.decode(bundle.packets[index], replies[index]).outcome
    text = full.render(result.note)
    assert bundle.snapshot.handwritten_text in text
    if 0 in unavailable:
        assert result.note.summary.review_sources == ("T2",)
    if 1 in unavailable:
        assert result.note.decisions.review_sources == ("T3",)
    store = Store(tmp_path)
    saved = w.save(result, store)
    inspection = store.load(bundle.generation_id)
    assert saved.generation_id == bundle.generation_id
    assert inspection.note == full.loads(full.dumps(result.note)) == result.note
    assert inspection.markdown == text and not inspection.markdown_changed
    # Attempt/raw evidence is deliberately returned separately from the existing archive.
    assert len([p for p in saved.path.iterdir()]) == 5
    assert all(
        p.name in {"snapshot.json", "full-note.json", "generated.md", "note.md", "manifest.json"}
        for p in saved.path.iterdir()
    )


def test_three_valid_empty_sections_remain_draft_without_claiming_no_work(tmp_path: Path) -> None:
    bundle = g.prepare(snapshot(""), "offline-empty")
    result = generate(bundle, Fake([raw(kind, empty=True) for kind in g.KINDS]))
    assert not result.note.incomplete
    assert (
        not result.note.summary.items
        and not result.note.decisions.items
        and not result.note.work.groups
    )
    assert all(attempt.outcome.state == "draft" for attempt in result.attempts)
    assert "does not establish absence of work" in full.render(result.note)
    w.save(result, Store(tmp_path))
    assert Store(tmp_path).load("offline-empty").note == result.note


@pytest.mark.parametrize("index", range(3))
@pytest.mark.parametrize("failure", ["timeout", "os", "partial"])
def test_expected_transport_failures_preserve_partial_evidence_and_other_sections(
    index: int,
    failure: str,
) -> None:
    replies: list[bytes | BaseException] = [raw(kind) for kind in g.KINDS]
    partial = raw(g.KINDS[index])[:-1]
    replies[index] = (
        TimeoutError("Synthetic timeout")
        if failure == "timeout"
        else OSError("Synthetic IO failure")
        if failure == "os"
        else w.TransportFailure("Synthetic partial response", raw=partial)
    )
    fake = Fake(replies)
    result = generate(g.prepare(snapshot(), "transport"), fake)
    assert len(fake.calls) == 3
    attempt = result.attempts[index]
    assert attempt.outcome.state == "unavailable"
    assert attempt.failure is not None and attempt.failure.stage == "transport"
    assert attempt.raw == (partial if failure == "partial" else None)
    assert attempt.raw_sha256 == (g._hash(partial) if failure == "partial" else None)
    assert all(a.failure is None for i, a in enumerate(result.attempts) if i != index)


@pytest.mark.parametrize("context", [(), ("N1",), ("T99",), ("T1", "T1"), ["T1"], None])
def test_invalid_focused_prose_failure_context_has_zero_calls(
    context: Any,
    tmp_path: Path,
) -> None:
    fake = Fake()
    with pytest.raises((ValueError, TypeError)):
        w.generate(
            g.prepare(snapshot(), "invalid-focus"),
            fake,
            summary_failure_refs=("T1",),
            decisions_failure_refs=context,
        )
    assert fake.calls == [] and inventory(tmp_path) == {}


@pytest.mark.parametrize("mode", ["turns", "bytes"])
def test_blanket_or_oversized_host_failure_context_rejected_up_front(mode: str) -> None:
    saved = replace(
        snapshot(),
        transcript="".join(
            f"[00:00:0{i}] Pat: {'x' * 5000 if mode == 'bytes' and i == 0 else 'Focused.'}\n"
            for i in range(5)
        ),
    )
    fake = Fake()
    with pytest.raises(ValueError, match="focused"):
        w.generate(
            g.prepare(saved, "focus-limit"),
            fake,
            summary_failure_refs=("T1",) if mode == "bytes" else ("T1", "T2", "T3", "T4"),
            decisions_failure_refs=("T5",),
        )
    assert not fake.calls


@pytest.mark.parametrize("mode", ["body", "writing", "request", "mixed", "binding", "metadata"])
def test_invalid_whole_bundle_preflight_stops_before_any_transport_or_save(
    mode: str, tmp_path: Path
) -> None:
    bundle = g.prepare(snapshot(), "preflight")
    if mode == "body":
        object.__setattr__(bundle.packets[2], "body", b"{}")
    elif mode == "writing":
        object.__setattr__(bundle.snapshot, "handwritten_text", "Changed")
    elif mode == "request":
        object.__setattr__(bundle.packets[2], "request_id", "other")
    elif mode == "mixed":
        other = g.prepare(snapshot(), "other")
        object.__setattr__(bundle, "packets", (*bundle.packets[:2], other.packets[2]))
    elif mode == "binding":
        object.__setattr__(bundle, "binding", "changed")
    else:
        object.__setattr__(bundle.snapshot, "started_at", "bad")
    fake = Fake()
    with pytest.raises((ValueError, TypeError)):
        w.save(generate(bundle, fake), Store(tmp_path))
    assert not fake.calls and inventory(tmp_path) == {}


@pytest.mark.parametrize("index", range(3))
@pytest.mark.parametrize("error_type", [KeyboardInterrupt, SystemExit])
def test_interrupt_at_each_section_propagates_without_further_calls_or_saves(
    index: int,
    error_type: type[BaseException],
    tmp_path: Path,
) -> None:
    replies: list[bytes | BaseException] = [raw(kind) for kind in g.KINDS]
    replies[index] = error_type()
    fake = Fake(replies)
    with pytest.raises(error_type):
        w.save(generate(g.prepare(snapshot(), "interrupt"), fake), Store(tmp_path))
    assert len(fake.calls) == index + 1 and inventory(tmp_path) == {}


def test_interrupt_during_preflight_propagates_before_calls_or_save(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    fake = Fake()
    bundle = g.prepare(snapshot(), "early-interrupt")

    def interrupted(*args: Any) -> Any:
        raise KeyboardInterrupt

    monkeypatch.setattr(w, "_unavailable", interrupted)
    with pytest.raises(KeyboardInterrupt):
        w.save(generate(bundle, fake), Store(tmp_path))
    assert not fake.calls and inventory(tmp_path) == {}


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("with_transport_failure", [False, True])
def test_callback_input_or_identity_mutation_is_fatal_even_with_expected_failure(
    index: int,
    with_transport_failure: bool,
    tmp_path: Path,
) -> None:
    bundle = g.prepare(snapshot(), "mutated")
    calls: list[bytes] = []

    def transport(body: bytes) -> bytes:
        slot = len(calls)
        calls.append(body)
        if slot == index:
            object.__setattr__(bundle.packets[2], "request_id", "changed-during-call")
            if with_transport_failure:
                raise TimeoutError("Synthetic timeout")
        return raw(g.KINDS[slot])

    with pytest.raises(ValueError):
        w.save(generate(bundle, transport), Store(tmp_path))
    assert len(calls) == index + 1 and inventory(tmp_path) == {}


@pytest.mark.parametrize(
    "error", [ValueError("programmer"), TypeError("programmer"), RuntimeError("bug")]
)
def test_unexpected_transport_errors_propagate_without_more_calls(
    error: Exception, tmp_path: Path
) -> None:
    fake = Fake([raw("summary"), error, raw("work")])
    with pytest.raises(type(error)):
        w.save(generate(g.prepare(snapshot(), "unexpected"), fake), Store(tmp_path))
    assert len(fake.calls) == 2 and inventory(tmp_path) == {}


@pytest.mark.parametrize("value", [None, "{}", {"items": []}, bytearray(b"{}")])
def test_invalid_transport_return_type_is_fatal(value: Any, tmp_path: Path) -> None:
    calls: list[bytes] = []

    def transport(body: bytes) -> bytes:
        calls.append(body)
        return value

    with pytest.raises(TypeError):
        w.save(generate(g.prepare(snapshot(), "bad-transport"), transport), Store(tmp_path))
    assert len(calls) == 1 and inventory(tmp_path) == {}


@pytest.mark.parametrize("change", ["raw", "outcome", "packet", "generation", "note", "error"])
def test_attempt_or_composed_note_mutation_prevents_save(change: str, tmp_path: Path) -> None:
    result = generate(g.prepare(snapshot(), "one"), Fake())
    attempt = result.attempts[0]
    if change == "raw":
        object.__setattr__(attempt, "raw", raw("summary", empty=True))
    elif change == "outcome":
        assert type(attempt.outcome) is Section
        object.__setattr__(attempt.outcome.items[0], "text", "Changed")
    elif change == "packet":
        object.__setattr__(attempt.packet, "request_id", "Changed")
    elif change == "generation":
        other = generate(g.prepare(snapshot(), "two"), Fake())
        object.__setattr__(
            result, "attempts", (result.attempts[0], other.attempts[1], result.attempts[2])
        )
    elif change == "note":
        object.__setattr__(result, "note", generate(g.prepare(snapshot(), "two"), Fake()).note)
    else:
        object.__setattr__(attempt, "failure", w.Failure("decode", "DecodeError", "Changed"))
    with pytest.raises((ValueError, TypeError)):
        w.save(result, Store(tmp_path))
    assert inventory(tmp_path) == {}


def test_save_failure_is_distinct_propagates_and_never_reinvokes_transport(tmp_path: Path) -> None:
    class BrokenStore(Store):
        def save(self, note: full.FullNote) -> Any:
            raise OSError("Synthetic archive failure")

    fake = Fake()
    result = generate(g.prepare(snapshot(), "save-failure"), fake)
    with pytest.raises(OSError, match="archive failure"):
        w.save(result, BrokenStore(tmp_path))
    assert len(fake.calls) == 3 and all(a.failure is None for a in result.attempts)
    assert inventory(tmp_path) == {}


def test_new_incomplete_generation_preserves_complete_edited_prior_and_refuses_duplicate(
    tmp_path: Path,
) -> None:
    store = Store(tmp_path)
    old = generate(g.prepare(snapshot(), "older-complete"), Fake())
    older = w.save(old, store)
    edit = b"Owner edit\r\n\r\nExact manually revised note.  \r\n"
    (older.path / "note.md").write_bytes(edit)
    before = inventory(older.path)
    fake = Fake([TimeoutError("Synthetic unavailable"), raw("decisions"), raw("work")])
    newer = generate(g.prepare(snapshot(), "newer-incomplete"), fake)
    saved = w.save(newer, store)
    assert saved.path != older.path and newer.note.incomplete
    assert inventory(older.path) == before
    inspection = store.load("older-complete")
    assert inspection.markdown_changed and inspection.markdown_bytes == edit
    assert inspection.note == old.note
    assert store.load("newer-incomplete").note == newer.note
    assert len(store.list_generations()) == 2
    archived = inventory(tmp_path)
    with pytest.raises(FileExistsError):
        w.save(newer, store)
    assert inventory(tmp_path) == archived and len(fake.calls) == 3


@pytest.mark.parametrize("case_index", range(40))
def test_all_forty_original_inputs_mechanical_three_packet_decode_assemble_archive_roundtrip(
    case_index: int,
    tmp_path: Path,
) -> None:
    # Familiar synthetic sources only; these authored selections do not grade source meaning.
    pairs = json.loads((ROOT / "evaluation/m10/v11/pairs.json").read_bytes())
    pair = pairs[case_index]
    meeting = pair["meeting"]
    saved = Snapshot(
        meeting["title"],
        meeting["started_at"],
        tuple(meeting["attendees"]),
        meeting["my_name"],
        pair["transcript"],
        pair["handwritten_text"],
    )
    bundle = g.prepare(saved, "mechanical/" + pair["id"])
    fake = Fake(
        [
            line(event('{"items":[{"text":"Authored mechanical point.","sources":["T1"]}]}')),
            raw("decisions", empty=True),
            line(event('{"groups":[["T1"]]}')),
        ]
    )
    result = w.generate(bundle, fake, summary_failure_refs=("T1",), decisions_failure_refs=("T1",))
    assert len(fake.calls) == 3 and not result.note.incomplete
    assert full.loads(full.dumps(result.note)) == result.note
    store = Store(tmp_path)
    w.save(result, store)
    inspection = store.load(bundle.generation_id)
    assert inspection.note == result.note
    assert inspection.markdown_bytes == full.render(result.note).encode("utf-8")
    assert inspection.note.snapshot.handwritten_text == pair["handwritten_text"]


def test_documented_fake_example_runs_offline() -> None:
    text = Path(__file__).with_name("FULL_NOTE_WORKFLOW.md").read_text()
    snippets = text.split("```python\n")[1:]
    assert len(snippets) == 1
    code = snippets[0].split("```")[0]
    exec(compile(code, "FULL_NOTE_WORKFLOW.md", "exec"), {})


@pytest.mark.parametrize("field", ["transcript", "handwritten_text"])
def test_oversized_complete_inputs_stop_before_transport_and_save(
    field: str, tmp_path: Path
) -> None:
    saved = snapshot()
    value = "界" * 9000
    if field == "transcript":
        value = "[00:00:00] Sam: " + value
    saved = replace(saved, **{field: value})
    fake = Fake()
    with pytest.raises(ValueError, match="estimated context"):
        w.save(generate(g.prepare(saved, "oversized"), fake), Store(tmp_path))
    assert not fake.calls and inventory(tmp_path) == {}


@pytest.mark.parametrize("error_type", [KeyboardInterrupt, SystemExit])
def test_store_interrupts_propagate_with_valid_attempts_retained(
    error_type: type[BaseException],
    tmp_path: Path,
) -> None:
    class InterruptedStore(Store):
        def save(self, note: full.FullNote) -> Any:
            raise error_type()

    fake = Fake()
    result = generate(g.prepare(snapshot(), "save-interrupt"), fake)
    with pytest.raises(error_type):
        w.save(result, InterruptedStore(tmp_path))
    assert len(fake.calls) == 3 and all(a.failure is None for a in result.attempts)
    assert inventory(tmp_path) == {}


@pytest.mark.parametrize("index", [0, 1])
def test_nested_escaped_surrogate_prose_keeps_independent_sections_and_raw_evidence(
    index: int,
    tmp_path: Path,
) -> None:
    bundle = g.prepare(snapshot(), "nested-surrogate-isolation")
    wire = line(event(r'{"items":[{"text":"Claim \ud800","sources":["T1"]}]}'))
    replies = [wire if slot == index else raw(kind) for slot, kind in enumerate(g.KINDS)]
    fake = Fake(replies)
    result = generate(bundle, fake)
    assert fake.calls == [packet.body for packet in bundle.packets]
    failed = result.attempts[index]
    assert failed.failure is not None and failed.failure.stage == "decode"
    assert failed.failure.error_type == "DecodeError"
    assert failed.outcome.state == "unavailable"
    assert failed.raw == wire and failed.raw_sha256 == g._hash(wire)
    for slot, attempt in enumerate(result.attempts):
        if slot != index:
            assert attempt.failure is None
            assert attempt.outcome == g.decode(bundle.packets[slot], replies[slot]).outcome
    assert result.note.incomplete and result.note.work.groups
    assert not (result.note.summary if index == 0 else result.note.decisions).items
    store = Store(tmp_path)
    w.save(result, store)
    assert store.load(bundle.generation_id).note == result.note


@pytest.mark.parametrize("index", range(3))
@pytest.mark.parametrize("exception_kind", ["os", "transport"])
@pytest.mark.parametrize(
    "message, expected",
    [
        ("", None),
        (" ", None),
        ("\t\r\n", None),
        ("\ud800", None),
        ("Synthetic private diagnostic", "Synthetic private diagnostic"),
    ],
)
def test_transport_diagnostics_keep_failure_isolation_and_partial_evidence(
    index: int,
    exception_kind: str,
    message: str,
    expected: str | None,
) -> None:
    bundle = g.prepare(snapshot(), "blank-diagnostic-isolation")
    partial = raw(g.KINDS[index])[:-1]
    error = OSError(message) if exception_kind == "os" else w.TransportFailure(message, raw=partial)
    replies: list[bytes | BaseException] = [raw(kind) for kind in g.KINDS]
    replies[index] = error
    fake = Fake(replies)
    result = generate(bundle, fake)
    assert fake.calls == [packet.body for packet in bundle.packets]
    failed = result.attempts[index]
    assert failed.failure is not None and failed.failure.stage == "transport"
    assert failed.failure.error_type == type(error).__name__
    assert failed.failure.message == (type(error).__name__ if expected is None else expected)
    assert failed.outcome.state == "unavailable"
    assert failed.raw == (None if exception_kind == "os" else partial)
    assert failed.raw_sha256 == (None if exception_kind == "os" else g._hash(partial))
    assert result.note.incomplete
    for slot, attempt in enumerate(result.attempts):
        if slot != index:
            assert attempt.failure is None
            assert attempt.outcome == g.decode(bundle.packets[slot], raw(g.KINDS[slot])).outcome
