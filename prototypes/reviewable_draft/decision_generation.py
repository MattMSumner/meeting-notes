"""Pure fixed-settings request bytes and strict complete-stream agreement decoding."""

# pyright: reportPrivateUsage=false
# full_note_generation is pure; do not import runtime probes or capture collectors.

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any

from . import decision_review as review
from .full_note_generation import CONTEXT, MODEL, OVERHEAD, PREDICT, SCHEMA_PREFIX, _content
from .generation import _json, _load
from .model import Snapshot


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _body(prepared: review.Prepared) -> bytes:
    body = prepared.payload()
    body["messages"][0]["content"] += (
        SCHEMA_PREFIX
        + json.dumps(
            body["format"],
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    )
    body.update(
        model=MODEL,
        stream=True,
        think=True,
        options={"temperature": 1, "num_ctx": CONTEXT, "num_predict": PREDICT},
    )
    raw = _json(body).encode("utf-8", errors="strict")
    # Full UTF8 request bytes, duplicated schema, full output reserve and framing allowance.
    # Conservative estimate only; not a token measurement or permission to send.
    if len(raw) + PREDICT + OVERHEAD > CONTEXT:
        raise ValueError("Complete request exceeds estimated context; not sent")
    return raw


@dataclass(frozen=True, slots=True)
class Prepared:
    selection: review.Prepared
    body: bytes = field(repr=False)
    body_sha256: str
    binding: str

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        review._packet(self.selection)
        if type(self.body) is not bytes or self.body != _body(self.selection):
            raise ValueError("Request body differs from complete input or settings")
        if self.body_sha256 != _hash(self.body) or self.binding != review._digest(
            "decision-wire-prepared-v1", [self.selection.binding, self.body_sha256]
        ):
            raise ValueError("Request hash or binding changed")

    def payload(self) -> dict[str, Any]:
        self.validate()
        return _load(self.body.decode("utf-8"))


def prepare(snapshot: Snapshot, host_generation: str) -> Prepared:
    """Prepare canonical complete bytes; this module has no sender or IO entrypoint."""
    selection = review.prepare(snapshot, host_generation)
    body = _body(selection)
    body_hash = _hash(body)
    return Prepared(
        selection,
        body,
        body_hash,
        review._digest("decision-wire-prepared-v1", [selection.binding, body_hash]),
    )


class DecodeError(ValueError):
    """The raw response did not supply a complete structurally valid selection."""


def _decode(packet: Prepared, raw: bytes) -> review.Result:
    try:
        content = _content(raw)
        content.encode("utf-8", errors="strict")
        data = review.full._fields(_load(content), "selections")
        rows = review._normalize(packet.selection.snapshot, data["selections"])
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        # Never expose a parser's fragments of content or private thinking.
        raise DecodeError("Raw response is not a complete valid agreement selection") from None
    # Construct and revalidate bound records outside the malformed-wire boundary.
    return review.decode(
        packet.selection,
        _json({"selections": [{"agreement": anchor, "context": refs} for anchor, refs in rows]}),
    )


def _packet(packet: Prepared) -> None:
    if type(packet) is not Prepared:
        raise TypeError("A decision wire Prepared input is required")
    packet.validate()


@dataclass(frozen=True, slots=True)
class Accepted:
    packet: Prepared
    raw: bytes = field(repr=False)
    raw_sha256: str
    outcome: review.Result
    binding: str

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        _packet(self.packet)
        if type(self.raw) is not bytes:
            raise TypeError("Complete raw NDJSON bytes are required")
        if self.raw_sha256 != _hash(self.raw):
            raise ValueError("Raw response hash changed")
        if type(self.outcome) is not review.Result:
            raise TypeError("Accepted outcome needs a decision Result")
        self.outcome.validate()
        if self.outcome != _decode(self.packet, self.raw):
            raise ValueError("Accepted outcome differs from request and raw response")
        if self.binding != review._digest(
            "decision-wire-accepted-v1",
            [self.packet.binding, self.raw_sha256, asdict(self.outcome)],
        ):
            raise ValueError("Accepted content or binding changed")


def decode(packet: Prepared, raw: bytes) -> Accepted:
    """Decode raw bytes only; input, integrity and control errors remain fatal."""
    _packet(packet)
    if type(raw) is not bytes:
        raise TypeError("Complete raw NDJSON bytes are required")
    outcome = _decode(packet, raw)
    raw_hash = _hash(raw)
    return Accepted(
        packet,
        raw,
        raw_hash,
        outcome,
        review._digest("decision-wire-accepted-v1", [packet.binding, raw_hash, asdict(outcome)]),
    )


def render(accepted: Accepted) -> str:
    if type(accepted) is not Accepted:
        raise TypeError("Rendering needs a decision Accepted response")
    accepted.validate()
    return review.render_result(accepted.outcome)


def dumps(packet: Prepared) -> str:
    _packet(packet)
    return (
        _json(
            {
                "version": review.VERSION,
                "kind": "decision-wire-prepared",
                "selection": asdict(packet.selection),
                "request_json": packet.body.decode("utf-8"),
                "body_sha256": packet.body_sha256,
                "binding": packet.binding,
            }
        )
        + "\n"
    )


def loads(content: str) -> Prepared:
    data = review._envelope(
        content, "decision-wire-prepared", "selection request_json body_sha256 binding"
    )
    if type(data["request_json"]) is not str:
        raise TypeError("Request must be UTF8 JSON text")
    return Prepared(
        review._prepared(data["selection"]),
        data["request_json"].encode("utf-8", errors="strict"),
        data["body_sha256"],
        data["binding"],
    )
