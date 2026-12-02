"""Offline request and adversarial complete-stream checks; no runner imports or inference."""

# pyright: reportPrivateUsage=false

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from typing import Any

import pytest

from . import full_note as full
from . import full_note_generation as g
from .model import Section, Snapshot

ROOT = Path(__file__).resolve().parents[2]
HISTORICAL = ROOT / "evaluation/m10/reviewable-draft/work-review-relevance-broader-1"


def snapshot(writing: str = "  Exact synthetic writing.\r\n\tKeep this.  ") -> Snapshot:
    return Snapshot(
        "Synthetic workflow",
        "2026-12-01T09:00:00-05:00",
        ("Pat",),
        "Sam",
        "[00:00:00] Sam: I will review and send.\n"
        "[00:00:05] Sam: I withdraw the review only.\n"
        "[00:00:10] Pat: Send not before Friday, unless finance objects.\n",
        writing,
    )


def event(content: str, *, done: bool = True, **extra: Any) -> dict[str, Any]:
    result: dict[str, Any] = {
        "model": g.MODEL,
        "message": {"role": "assistant", "content": content},
        "done": done,
    }
    if done:
        result["done_reason"] = "stop"
    result.update(extra)
    return result


def line(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=True, allow_nan=False).encode("utf-8") + b"\n"


def raw(kind: g.Kind, *, empty: bool = False) -> bytes:
    content = (
        {"groups": [] if empty else [["T1", "T2", "T3"]]}
        if kind == "work"
        else {
            "items": []
            if empty
            else [
                {
                    "text": "Review withdrawn; sending remains conditional.",
                    "sources": ["T1", "T2", "T3"],
                }
            ]
        }
    )
    return line(event(json.dumps(content), eval_count=38, prompt_eval_count=95))


def test_three_independent_packets_bind_complete_snapshot_writing_and_actual_bodies() -> None:
    saved = snapshot()
    prepared = g.prepare(saved, "offline-one")
    assert tuple(p.kind for p in prepared.packets) == g.KINDS
    assert (
        len({p.request_id for p in prepared.packets})
        == len({p.binding for p in prepared.packets})
        == 3
    )
    for packet in prepared.packets:
        assert packet.snapshot is saved
        assert packet.writing_sha256 == hashlib.sha256(saved.handwritten_text.encode()).hexdigest()
        assert packet.body_sha256 == hashlib.sha256(packet.body).hexdigest()
        body = packet.payload()
        assert body["model"] == g.MODEL and body["think"] is True and body["stream"] is True
        assert body["options"] == {"temperature": 1, "num_ctx": 32768, "num_predict": 8192}
        assert len(packet.body) + g.PREDICT + g.OVERHEAD <= g.CONTEXT
        assert body["messages"][0]["content"].endswith(
            g.SCHEMA_PREFIX
            + json.dumps(body["format"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            + "\n"
        )
        supplied = json.loads(body["messages"][1]["content"])
        if packet.kind != "work":
            assert supplied["original_writing"] == {"author": "Sam", "text": saved.handwritten_text}
        else:
            assert set(supplied) == {"meeting", "speech"}
        body["options"]["num_predict"] = 1
        assert packet.payload()["options"]["num_predict"] == 8192
        decoded = g.decode(packet, raw(packet.kind))
        decoded.validate()
        assert decoded.packet == packet and decoded.outcome.generation_id == "offline-one"
    assert g.SUMMARY_PROMPT != g.DECISIONS_PROMPT
    with pytest.raises(FrozenInstanceError):
        field = "kind"
        setattr(prepared.packets[0], field, "work")


def test_accepted_work_wire_and_prompt_equal_all_thirteen_frozen_cases() -> None:
    requests = json.loads(
        (
            ROOT / "evaluation/m10/reviewable-draft/"
            "work-review-relevance-broader-1-analysis/requests.json"
        ).read_bytes()
    )
    snapshots = json.loads((HISTORICAL / "snapshots.json").read_bytes())
    prompt = (
        ROOT / "evaluation/m10/reviewable-draft/work-review-relevance-broader-1-analysis/prompt.txt"
    ).read_bytes()
    assert g.WORK_PROMPT.encode() == prompt
    assert len(requests["cases"]) == 13
    for case, declared in requests["cases"].items():
        original = snapshots[case]
        saved = Snapshot(
            original["title"],
            original["started_at"],
            tuple(original["attendees"]),
            original["my_name"],
            original["transcript"],
            original["handwritten_text"],
        )
        packet = g.prepare(saved, "offline-wire/" + case).packets[2]
        assert packet.snapshot_id == original["snapshot_id"]
        assert packet.payload() == declared["payload"]
        assert packet.body == g._json(declared["payload"]).encode("utf-8")
        assert packet.body_sha256 == declared["request_sha256"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", "Changed"),
        ("transcript", "[00:00:00] Pat: Changed."),
        ("handwritten_text", "Changed writing"),
        ("started_at", "2026-12-02T09:00:00-05:00"),
        ("my_name", "Other"),
        ("attendees", ("Other",)),
    ],
)
def test_changed_complete_input_is_rejected_even_with_existing_refs(
    field: str, value: object
) -> None:
    packet = g.prepare(snapshot(), "one").packets[0]
    with pytest.raises((ValueError, TypeError)):
        replace(packet, snapshot=replace(packet.snapshot, **{field: value}))
    object.__setattr__(packet.snapshot, field, value)
    with pytest.raises((ValueError, TypeError)):
        g.decode(packet, raw("summary"))


@pytest.mark.parametrize(
    "field,value",
    [
        ("body", b"{}"),
        ("body_sha256", "changed"),
        ("binding", "changed"),
        ("writing_sha256", "changed"),
        ("snapshot_id", "changed"),
        ("request_id", "changed"),
        ("generation_id", "other"),
        ("kind", "decisions"),
    ],
)
def test_each_packet_identity_body_and_binding_is_revalidated(field: str, value: object) -> None:
    packet = g.prepare(snapshot(), "one").packets[0]
    object.__setattr__(packet, field, value)
    with pytest.raises((ValueError, TypeError)):
        g.decode(packet, raw("summary"))


def test_even_rehashed_request_schema_prompt_options_or_writing_drift_is_rejected() -> None:
    for change in ("schema", "prompt", "options", "writing"):
        packet = g.prepare(snapshot(), "one").packets[0]
        body = packet.payload()
        if change == "schema":
            body["format"]["additionalProperties"] = True
        elif change == "prompt":
            body["messages"][0]["content"] += "Changed"
        elif change == "options":
            body["options"]["temperature"] = 0
        else:
            user = json.loads(body["messages"][1]["content"])
            user["original_writing"]["text"] = "Changed"
            body["messages"][1]["content"] = g._json(user)
        altered = g._json(body).encode()
        with pytest.raises(ValueError):
            replace(packet, body=altered, body_sha256=g._hash(altered))


@pytest.mark.parametrize(
    "change", ["reorder", "missing", "extra", "mixed_generation", "mixed_writing"]
)
def test_bundle_refuses_missing_reordered_or_mixed_packets(change: str) -> None:
    bundle = g.prepare(snapshot(), "one")
    packets = bundle.packets
    if change == "reorder":
        packets = (packets[1], packets[0], packets[2])
    elif change == "missing":
        packets = packets[:2]
    elif change == "extra":
        packets = (*packets, packets[0])
    else:
        other = g.prepare(snapshot("Other") if change == "mixed_writing" else snapshot(), "two")
        packets = (packets[0], other.packets[1], packets[2])
    with pytest.raises(ValueError):
        replace(bundle, packets=packets, binding=g._digest([p.binding for p in packets]))


@pytest.mark.parametrize(
    "field,value",
    [
        ("handwritten_text", None),
        ("handwritten_text", b"missing"),
        ("attendees", ["Pat"]),
        ("my_name", " "),
        ("title", 7),
        ("started_at", "yesterday"),
        ("started_at", "2026-12-01T09:00:00"),
        ("handwritten_text", "\ud800"),
    ],
)
def test_invalid_or_missing_original_input_fails_preparation(field: str, value: object) -> None:
    saved = snapshot()
    object.__setattr__(saved, field, value)
    with pytest.raises((ValueError, TypeError, UnicodeError)):
        g.prepare(saved, "offline")


@pytest.mark.parametrize("identity", ["", " ", "../escape", "\ud800", None, 7])
def test_invalid_host_generation_fails_preparation(identity: Any) -> None:
    with pytest.raises((ValueError, TypeError, UnicodeError)):
        g.prepare(snapshot(), identity)


def test_context_counts_utf8_writing_schema_output_overhead_without_truncation() -> None:
    # These byte-heavy characters expose a chars/3 estimate and missing-writing checks.
    saved = snapshot("界" * 9000)
    with pytest.raises(ValueError, match="estimated context"):
        g.prepare(saved, "offline")
    assert saved.handwritten_text == "界" * 9000
    empty = g.prepare(snapshot(""), "offline")
    assert all(p.snapshot.handwritten_text == "" for p in empty.packets)


def malformed_streams() -> list[bytes]:
    complete = raw("summary", empty=True)
    base = event('{"items":[]}')
    cases = [
        b"",
        b"\xff\n",
        b"{}\n",
        b"[]\n",
        b"null\n",
        b"\n",
        complete[:-1],
        complete + b" ",
        complete + b"\n",
        complete + complete,
        line(event('{"items":[]}', done=False)),
        line(event('{"items":[]}', done_reason="length")),
        b'{"model":"x","model":"y"}\n',
        line(base).replace(b'"done": true', b'"done": true, "done": true'),
        line(base).replace(b'"content":', b'"content": "", "content":'),
        line(base).replace(b'"done": true', b'"done": NaN'),
        line(base).replace(b'"content":', b'"content": Infinity, "extra":'),
        line(event('{"items":[]}')) + b'{"done":',
        line(event('{"items":[]}', done=False, eval_count=1)),
        line(event('{"items":[]}', done=False, done_reason="stop")),
        line(event('{"items":[]}', eval_count=8193)),
    ]
    invalid_fields: list[tuple[str, Any]] = [
        ("model", "other"),
        ("model", 1),
        ("done", 1),
        ("done_reason", None),
        ("done_reason", "error"),
        ("created_at", 1),
        ("unknown", True),
        ("error", "failed"),
        ("message", []),
        ("message", {"role": "assistant"}),
        ("message", {"role": "user", "content": "{}"}),
        ("message", {"role": "assistant", "content": 1}),
        ("message", {"role": "assistant", "content": "{}", "extra": 1}),
        ("message", {"role": "assistant", "content": "{}", "thinking": []}),
        ("message", {"role": "assistant", "content": "\ud800"}),
        ("created_at", "\ud800"),
    ]
    for field, value in invalid_fields:
        cases.append(line({**base, field: value}))
    missing = dict(base)
    del missing["done_reason"]
    cases.append(line(missing))
    for count in g.COUNTS:
        for value in (-1, True, 1.5, "1", None):
            cases.append(line({**base, count: value}))
    return cases


@pytest.mark.parametrize("wire", malformed_streams(), ids=lambda data: g._hash(data)[:12])
def test_malformed_truncated_length_or_error_stream_never_yields_content(wire: bytes) -> None:
    for packet in g.prepare(snapshot(), "offline").packets:
        with pytest.raises(g.DecodeError):
            g.decode(packet, wire)


def test_every_byte_truncation_of_otherwise_valid_reply_is_rejected() -> None:
    for packet in g.prepare(snapshot(), "offline").packets:
        wire = raw(packet.kind)
        for length in range(len(wire)):
            with pytest.raises(g.DecodeError):
                g.decode(packet, wire[:length])


def test_multievent_unicode_content_terminal_counters_and_optional_counter_absence() -> None:
    packet = g.prepare(snapshot(), "offline").packets[0]
    first = event('{"items":[{"text":"Café ', done=False)
    counters: dict[str, Any] = {key: 0 for key in g.COUNTS if key != "eval_count"}
    last = event('condition.","sources":["T3"]}]}', eval_count=8192, **counters)
    first["message"]["thinking"] = ""
    accepted = g.decode(packet, line(first) + line(last))
    assert accepted.outcome == full.prose(
        packet.snapshot,
        "offline",
        "summary",
        '{"items":[{"text":"Café condition.","sources":["T3"]}]}',
    )
    assert accepted.raw == line(first) + line(last)
    assert g.decode(packet, line(event('{"items":[]}'))).outcome.state == "draft"


@pytest.mark.parametrize(
    "content",
    [
        '{"items":[],"state":"draft"}',
        '{"items":[],"generation_id":"one"}',
        '{"items":[],"notice":"review"}',
        '{"items":[{"text":"Claim","sources":["N1"]}]}',
        '{"items":[{"text":"Claim","sources":["T99"]}]}',
        '{"items":[{"text":"Claim","sources":[]}]}',
        '{"items":[{"text":"Claim","sources":["T1"],"owner":"Sam"}]}',
        '{"items":[{"text":true,"sources":["T1"]}]}',
        '{"items":[],"items":[]}',
        '{"items":NaN}',
        '{"items":[]} trailing',
    ],
)
def test_prose_items_only_and_speech_only_contract(content: str) -> None:
    packet = g.prepare(snapshot(), "offline").packets[0]
    with pytest.raises(g.DecodeError):
        g.decode(packet, line(event(content)))


@pytest.mark.parametrize(
    "content",
    [
        '{"groups":[],"state":"draft"}',
        '{"groups":[["N1"]]}',
        '{"groups":[[]]}',
        '{"groups":[["T99"]]}',
        '{"groups":[[true]]}',
        '{"groups":[]} trailing',
        '{"groups":[],"groups":[]}',
        '{"groups":null}',
    ],
)
def test_work_uses_existing_strict_groups_decoder(content: str) -> None:
    packet = g.prepare(snapshot(), "offline").packets[2]
    with pytest.raises(g.DecodeError):
        g.decode(packet, line(event(content)))


def test_accepted_records_revalidate_raw_prose_request_and_generation() -> None:
    for change in ("raw", "prose", "request", "generation"):
        packet = g.prepare(snapshot(), "one").packets[0]
        accepted = g.decode(packet, raw("summary"))
        if change == "raw":
            object.__setattr__(accepted, "raw", raw("summary", empty=True))
        elif change == "prose":
            assert type(accepted.outcome) is Section
            object.__setattr__(accepted.outcome.items[0], "text", "Changed claim")
        elif change == "request":
            object.__setattr__(packet, "request_id", "Changed")
        else:
            object.__setattr__(accepted, "packet", g.prepare(snapshot(), "two").packets[0])
        with pytest.raises((ValueError, TypeError)):
            accepted.validate()


def test_imports_have_no_file_or_network_side_effects_or_historical_runner_imports() -> None:
    code = """
import sys

def audit(event, args):
    if event == "open" and isinstance(args[0], (str, bytes)):
        name = str(args[0])
        if not name.endswith((".py", ".pyc", ".so", ".pth")):
            raise RuntimeError("Unexpected import file IO")
    if event.startswith(("socket.", "subprocess.")):
        raise RuntimeError("Unexpected import external IO")
sys.addaudithook(audit)
from prototypes.reviewable_draft import full_note_generation, full_note_workflow
assert "prototypes.reviewable_draft.runtime_probe" not in sys.modules
assert not any("work_review_relevance" in name for name in sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode()
    for path in (ROOT / "src").rglob("*.py"):
        assert "prototypes" not in path.read_text()


@pytest.mark.parametrize("kind", ["summary", "decisions"])
def test_nested_escaped_surrogate_prose_is_a_decode_failure(kind: full.ProseKind) -> None:
    packet = g.prepare(snapshot(), "nested-surrogate").packets[g.KINDS.index(kind)]
    content = r'{"items":[{"text":"Claim \ud800","sources":["T1"]}]}'
    wire = line(event(content))
    wire.decode("utf-8", errors="strict")
    with pytest.raises(g.DecodeError):
        g.decode(packet, wire)
