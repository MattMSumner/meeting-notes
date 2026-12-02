# pyright: reportPrivateUsage=false

import json
import os
import subprocess
import sys
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from typing import Any

import pytest

from . import decision_generation as generation
from . import decision_review as review
from . import work_review as work
from .decision_examples import ROOT, frozen_snapshots
from .test_decision_review import snapshot

CONTENT = '{"selections":[{"agreement":"T2","context":["T1","T3","T4"]}]}'


def event(content: Any = CONTENT, **changes: Any) -> dict[str, Any]:
    return {
        "model": generation.MODEL,
        "message": {"role": "assistant", "content": content, "thinking": "PRIVATE_THINKING"},
        "done": True,
        "done_reason": "stop",
        **changes,
    }


def line(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=True) + "\n").encode()


def packet() -> generation.Prepared:
    return generation.prepare(snapshot(), "offline")


def test_canonical_complete_request_has_fixed_settings_and_schema_appendix() -> None:
    prepared = packet()
    body = prepared.payload()
    assert body["model"] == "qwen3.5:9b-q4_K_M"
    assert body["stream"] is True and body["think"] is True
    assert body["options"] == {"temperature": 1, "num_ctx": 32768, "num_predict": 8192}
    assert "seed" not in body["options"]
    prompt, schema = body["messages"][0]["content"].split(generation.SCHEMA_PREFIX)
    assert prompt == review.PROMPT
    assert json.loads(schema) == body["format"]
    assert prepared.body == review._json(body).encode("utf-8")
    assert snapshot().handwritten_text not in prepared.body.decode()
    assert generation.loads(generation.dumps(prepared)) == prepared
    assert packet().binding == prepared.binding
    body["options"]["num_predict"] = 1
    assert prepared.payload() != body
    with pytest.raises(FrozenInstanceError):
        attribute = "body"
        setattr(prepared, attribute, b"changed")


def test_context_accounts_full_utf8_bytes_and_full_output_overhead_before_truncation() -> None:
    saved = snapshot()
    baseline = generation.prepare(saved, "offline")
    remaining = generation.CONTEXT - generation.PREDICT - generation.OVERHEAD - len(baseline.body)
    boundary = replace(saved, transcript=saved.transcript + "x" * remaining)
    exact = generation.prepare(boundary, "offline")
    assert len(exact.body) + 8192 + 1024 == 32768
    with pytest.raises(ValueError, match="exceeds estimated context"):
        generation.prepare(replace(boundary, transcript=boundary.transcript + "x"), "offline")
    # Same number of characters as boundary, but two bytes per added Unicode character.
    with pytest.raises(ValueError, match="exceeds estimated context"):
        generation.prepare(replace(saved, transcript=saved.transcript + "é" * remaining), "offline")
    assert exact.selection.snapshot.transcript == boundary.transcript


def test_complete_multi_event_stream_reassembles_content_and_preserves_raw_privately() -> None:
    partial = event(CONTENT[:31], done=False)
    del partial["done_reason"]
    raw = line(partial) + line(
        event(CONTENT[31:], eval_count=8192, prompt_eval_count=10, total_duration=123456789)
    )
    accepted = generation.decode(packet(), raw)
    assert accepted.raw == raw
    assert accepted.outcome.selections[0].agreement == "T2"
    assert "PRIVATE_THINKING" not in repr(accepted)
    assert "PRIVATE_THINKING" not in generation.render(accepted)
    assert accepted.raw_sha256 == generation._hash(raw)
    accepted.validate()


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"{}",
        b"{}\n",
        b"null\n",
        b"[]\n",
        b"\xff\n",
        b"{\n",
        line(event())[:-1],
        line(event()) + b"\n",
        line(event()) + line(event()),
        line(event()) + b"trailing",
        line({"error": "PRIVATE_THINKING"}),
        line(event(done=False)),
        line(event(done="true")),
        line(event(done=1)),
        line(event(done=None)),
        line(event(done_reason="length")),
        line(event(done_reason=None)),
        line(event(model="other")),
        line(event(model=None)),
        line(event(model=1)),
        line(event(error="PRIVATE_THINKING")),
        line(event(extra="PRIVATE_THINKING")),
        line(event(created_at=True)),
        line(event(created_at="\ud800")),
        line(event(message={"role": "user", "content": CONTENT})),
        line(event(message={"role": "assistant", "content": CONTENT, "tool_calls": []})),
        line(event(message={"role": "assistant", "content": True})),
        line(event(message={"role": "assistant", "content": "\ud800"})),
        line(event(message={"role": "assistant", "content": CONTENT, "thinking": "\ud800"})),
        line(event(message={"role": "assistant", "content": CONTENT, "thinking": 1})),
        line(event(message={"role": "assistant"})),
        line(event(message=[])),
        line(event(eval_count=8193)),
        line(event(eval_count=True)),
        line(event(eval_count=-1)),
        line(event(eval_count=1.0)),
        line(event(eval_count=None)),
        line(event(eval_count=float("nan"))),
        line(event(eval_count=float("inf"))),
        b'{"model":"wrong","model":"qwen3.5:9b-q4_K_M","message":{"role":"assistant","content":"{}"},"done":true,"done_reason":"stop"}\n',
        line(event('{"selections":[],"selections":[]}')),
        line(event('{"items":[{"text":"Tag the release Friday","sources":["T1"]}]}')),
        line(event('{"selections":[{"agreement":"T2","context":[],"title":"Tag"}]}')),
        line(event('{"selections":[{"agreement":"N1","context":[]}]}')),
        line(event('{"selections":[{"agreement":"T2","context":["T2"]}]}')),
        line(event(CONTENT[:-2])),
        line(event(CONTENT + " trailing")),
        line(event(r'{"selections":[{"agreement":"T2","context":["\ud800"]}]}')),
    ],
)
def test_malformed_partial_wrong_identity_and_trailing_streams_fail_generically(raw: bytes) -> None:
    with pytest.raises(generation.DecodeError) as failure:
        generation.decode(packet(), raw)
    assert str(failure.value) == "Raw response is not a complete valid agreement selection"
    assert "PRIVATE_THINKING" not in repr(failure.value)


@pytest.mark.parametrize(
    "name",
    [
        "total_duration",
        "load_duration",
        "prompt_eval_duration",
        "eval_duration",
        "prompt_eval_count",
        "eval_count",
        "prompt_eval_cached_count",
    ],
)
def test_counters_are_nonnegative_integers_on_terminal_only(name: str) -> None:
    for value in (-1, True, 1.5, "1", None):
        with pytest.raises(generation.DecodeError):
            generation.decode(packet(), line(event(**{name: value})))
    partial = event("", done=False, **{name: 0})
    del partial["done_reason"]
    with pytest.raises(generation.DecodeError):
        generation.decode(packet(), line(partial) + line(event()))
    assert generation.decode(packet(), line(event(**{name: 0}))).outcome.state == "draft"


def test_empty_stop_is_valid_empty_selection_and_not_unavailable() -> None:
    accepted = generation.decode(packet(), line(event('{"selections":[]}')))
    assert accepted.outcome.state == "draft" and not accepted.outcome.selections
    assert "No passages selected" in generation.render(accepted)
    assert "Selection unavailable" not in generation.render(accepted)


@pytest.mark.parametrize(
    "change", ["request", "generation", "source", "raw", "raw_hash", "outcome", "binding"]
)
def test_request_and_accepted_integrity_changes_are_fatal(change: str) -> None:
    accepted = generation.decode(packet(), line(event()))
    if change == "request":
        object.__setattr__(accepted.packet, "body", b"changed")
    elif change == "generation":
        object.__setattr__(accepted.packet.selection, "generation_id", "other")
    elif change == "source":
        object.__setattr__(accepted.packet.selection.snapshot, "handwritten_text", "changed")
    elif change == "raw":
        object.__setattr__(accepted, "raw", line(event('{"selections":[]}')))
    elif change == "raw_hash":
        object.__setattr__(accepted, "raw_sha256", "changed")
    elif change == "outcome":
        object.__setattr__(accepted.outcome.selections[0], "context", ())
    else:
        object.__setattr__(accepted, "binding", "changed")
    for boundary in (lambda: accepted.validate(), lambda: generation.render(accepted)):
        with pytest.raises(ValueError) as failure:
            boundary()
        assert type(failure.value) is not generation.DecodeError


def test_rehashed_raw_and_mixed_result_still_require_reparsing() -> None:
    accepted = generation.decode(packet(), line(event()))
    raw = line(event('{"selections":[]}'))
    object.__setattr__(accepted, "raw", raw)
    object.__setattr__(accepted, "raw_sha256", generation._hash(raw))
    with pytest.raises(ValueError, match="outcome differs"):
        accepted.validate()
    accepted = generation.decode(packet(), line(event()))
    other = review.decode(review.prepare(snapshot(), "other"), CONTENT)
    object.__setattr__(accepted, "outcome", other)
    with pytest.raises(ValueError):
        accepted.validate()


def test_packet_input_type_and_control_exceptions_are_not_optional_decode_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(TypeError):
        generation.decode(work.prepare(snapshot(), "offline"), line(event()))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        generation.decode(packet(), "not bytes")  # type: ignore[arg-type]
    prepared = packet()
    object.__setattr__(prepared, "binding", "changed")
    with pytest.raises(ValueError) as failure:
        generation.decode(prepared, line(event()))
    assert type(failure.value) is not generation.DecodeError
    prepared = packet()
    for exception in (KeyboardInterrupt, SystemExit, RuntimeError):

        def control(raw: bytes, exception: type[BaseException] = exception) -> str:
            raise exception("control")

        monkeypatch.setattr(generation, "_content", control)
        with pytest.raises(exception):
            generation.decode(prepared, line(event()))


def test_wire_serialization_rejects_extra_fields_wrong_versions_and_tampering() -> None:
    data = json.loads(generation.dumps(packet()))
    mutations: tuple[dict[str, Any], ...] = (
        {"version": True},
        {"version": 2},
        {"kind": "full-note"},
        {"extra": "x"},
        {"body_sha256": "x"},
        {"request_json": "{}"},
        {"request_json": []},
    )
    for changes in mutations:
        with pytest.raises((TypeError, ValueError)):
            generation.loads(json.dumps({**data, **changes}))
    data["selection"]["extra"] = "x"
    with pytest.raises(ValueError):
        generation.loads(json.dumps(data))


@pytest.mark.parametrize("name", tuple(frozen_snapshots()))
def test_all_forty_original_inputs_mechanically_prepare_and_roundtrip(name: str) -> None:
    saved = frozen_snapshots()[name]
    prepared = generation.prepare(saved, "offline-forty/" + name)
    assert generation.loads(generation.dumps(prepared)) == prepared
    assert prepared.selection.snapshot == saved
    refs = [s.id for s in saved.sources if s.kind == "transcript"]
    payload = {"selections": [{"agreement": refs[0], "context": refs[1:]}]}
    # Deliberately mechanical: first anchor is not a semantic judgment for any case.
    accepted = generation.decode(prepared, line(event(json.dumps(payload))))
    assert review.loads(review.dumps(accepted.outcome)) == accepted.outcome
    assert accepted.outcome.snapshot == saved


def test_import_and_api_are_pure_and_do_not_load_runtime_io_graphs() -> None:
    code = """
import sys
import json
def audit(event, args):
    if event == "open" and isinstance(args[0], (str, bytes)):
        if not str(args[0]).endswith((".py", ".pyc", ".so", ".pth")):
            raise RuntimeError("Unexpected file IO")
    if event.startswith(("socket.", "subprocess.")):
        raise RuntimeError("Unexpected external IO")
sys.addaudithook(audit)
from prototypes.reviewable_draft import decision_generation as g, decision_review as r
from prototypes.reviewable_draft.model import Snapshot
assert not any(name.endswith(("runtime_probe", "diagnostic", "_http")) for name in sys.modules)
assert not any("full_note_examples" in name or "full_note_store" in name for name in sys.modules)
s = Snapshot("Synthetic", "2026-12-02T09:00:00-05:00", (), "Sam",
             "[00:00:00] Sam: Agreed.", "My writing")
p = g.loads(g.dumps(g.prepare(s, "offline")))
raw = (json.dumps({"model": g.MODEL, "message": {"role": "assistant",
       "content": json.dumps({"selections": []})}, "done": True,
       "done_reason": "stop"}) + chr(10)).encode()
a = g.decode(p, raw)
assert g.render(a)
assert r.loads(r.dumps(a.outcome)) == a.outcome
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=ROOT,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode()


def test_api_file_reads_are_forbidden_after_import(monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Unexpected file IO")

    monkeypatch.setattr("builtins.open", unexpected)
    monkeypatch.setattr(Path, "read_bytes", unexpected)
    accepted = generation.decode(packet(), line(event()))
    assert generation.render(accepted)
