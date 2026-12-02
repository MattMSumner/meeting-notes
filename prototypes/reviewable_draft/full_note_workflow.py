"""Explicit caller transport, section evidence and separate immutable archive publication."""

# pyright: reportPrivateUsage=false

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Literal, cast

from . import full_note as full
from . import full_note_generation as generation
from . import work_review as work
from .full_note_store import Saved, Store
from .model import Section

Transport = Callable[[bytes], bytes]
MAX_FAILURE_TURNS = 3
MAX_FAILURE_BYTES = 4096


class TransportFailure(Exception):
    """Expected caller transport failure, optionally retaining partial raw bytes."""

    def __init__(self, message: str, *, raw: bytes | None = None) -> None:
        if type(message) is not str or (raw is not None and type(raw) is not bytes):
            raise TypeError("Transport failure needs text and optional raw bytes")
        super().__init__(message)
        self.raw = raw


@dataclass(frozen=True, slots=True)
class Failure:
    stage: Literal["transport", "decode"]
    error_type: str
    message: str = field(repr=False)

    def validate(self) -> None:
        if type(self.stage) is not str or self.stage not in ("transport", "decode"):
            raise ValueError("Unknown failure stage")
        for value in (self.error_type, self.message):
            if type(value) is not str or not value.strip():
                raise ValueError("Failure evidence needs nonblank text")
            value.encode("utf-8", errors="strict")


def _unavailable(packet: generation.Packet, refs: tuple[str, ...]) -> generation.Outcome:
    if packet.kind == "work":
        return work.host_unavailable(work.prepare(packet.snapshot, packet.generation_id))
    section = full.unavailable(packet.snapshot, packet.generation_id, packet.kind, refs)
    sources = {source.id: source for source in packet.snapshot.sources}
    if (
        len(refs) > MAX_FAILURE_TURNS
        or sum(len(sources[ref].text.encode("utf-8")) for ref in refs) > MAX_FAILURE_BYTES
    ):
        raise ValueError("Failure context must be focused within turn and byte limits")
    return section


@dataclass(frozen=True, slots=True)
class Attempt:
    packet: generation.Packet
    failure_refs: tuple[str, ...]
    raw: bytes | None = field(repr=False)
    raw_sha256: str | None
    failure: Failure | None
    outcome: generation.Outcome
    binding: str

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if type(self.packet) is not generation.Packet:
            raise TypeError("Attempt needs a Packet")
        self.packet.validate()
        unavailable = _unavailable(self.packet, self.failure_refs)
        if self.packet.kind == "work" and self.failure_refs != ():
            raise ValueError("Work failure has no host-selected prose references")
        if self.raw is not None and type(self.raw) is not bytes:
            raise TypeError("Raw evidence must be bytes or unavailable")
        if self.raw_sha256 != (None if self.raw is None else generation._hash(self.raw)):
            raise ValueError("Attempt raw hash changed")
        if self.failure is None:
            if self.raw is None:
                raise ValueError("Accepted attempt needs complete raw bytes")
            expected = generation.decode(self.packet, self.raw).outcome
        else:
            if type(self.failure) is not Failure:
                raise TypeError("Failure evidence needs a Failure record")
            self.failure.validate()
            if self.failure.stage == "decode":
                if self.raw is None:
                    raise ValueError("Decode failure needs raw evidence")
                try:
                    generation.decode(self.packet, self.raw)
                except generation.DecodeError:
                    pass
                else:
                    raise ValueError("Valid content cannot masquerade as a decode failure")
            expected = unavailable
        if self.outcome != expected:
            raise ValueError("Attempt outcome differs from its bound evidence")
        self.outcome.validate()
        if self.binding != _binding(self):
            raise ValueError("Attempt binding changed")


def _binding(attempt: Attempt) -> str:
    return generation._digest(
        [
            attempt.packet.binding,
            attempt.failure_refs,
            attempt.raw_sha256,
            None if attempt.failure is None else asdict(attempt.failure),
            asdict(attempt.outcome),
        ]
    )


def _attempt(
    packet: generation.Packet,
    refs: tuple[str, ...],
    raw: bytes | None,
    failure: Failure | None,
    outcome: generation.Outcome,
) -> Attempt:
    # Build the same canonical binding without constructing an invalid temporary record.
    raw_hash = None if raw is None else generation._hash(raw)
    binding = generation._digest(
        [
            packet.binding,
            refs,
            raw_hash,
            None if failure is None else asdict(failure),
            asdict(outcome),
        ]
    )
    return Attempt(packet, refs, raw, raw_hash, failure, outcome, binding)


def _assemble(bundle: generation.Prepared, attempts: tuple[Attempt, ...]) -> full.FullNote:
    if len(attempts) != 3:
        raise ValueError("Exactly three attempts are required")
    summary, decisions, selected = (attempt.outcome for attempt in attempts)
    if (
        type(summary) is not Section
        or type(decisions) is not Section
        or type(selected) is not work.Result
    ):
        raise TypeError("Wrong section outcome records")
    return full.assemble(bundle.snapshot, bundle.generation_id, summary, decisions, selected)


@dataclass(frozen=True, slots=True)
class Result:
    bundle: generation.Prepared
    attempts: tuple[Attempt, ...]
    note: full.FullNote
    binding: str

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if type(self.bundle) is not generation.Prepared:
            raise TypeError("Workflow needs a Prepared bundle")
        self.bundle.validate()
        if type(self.attempts) is not tuple or len(self.attempts) != 3:
            raise ValueError("Workflow needs exactly three immutable attempts")
        for packet, attempt in zip(self.bundle.packets, self.attempts, strict=True):
            if type(attempt) is not Attempt:
                raise TypeError("Workflow needs Attempt records")
            attempt.validate()
            if attempt.packet != packet:
                raise ValueError("Mixed request, snapshot or generation evidence")
        if type(self.note) is not full.FullNote:
            raise TypeError("Workflow needs a fully composed note")
        self.note.validate()
        if self.note != _assemble(self.bundle, self.attempts):
            raise ValueError("Note differs from validated attempts")
        if self.binding != generation._digest(
            [self.bundle.binding, [a.binding for a in self.attempts], self.note.binding]
        ):
            raise ValueError("Workflow binding changed")


def generate(
    bundle: generation.Prepared,
    transport: Transport,
    *,
    summary_failure_refs: tuple[str, ...],
    decisions_failure_refs: tuple[str, ...],
) -> Result:
    """Call only the supplied transport, in order, once per section, with zero retries."""
    if type(bundle) is not generation.Prepared:
        raise TypeError("Generation needs a Prepared bundle")
    bundle.validate()
    if not callable(transport):
        raise TypeError("An explicit caller transport is required")
    refs = (summary_failure_refs, decisions_failure_refs, ())
    # Validate ALL fallback contexts before any transport, even if no failure will occur.
    for packet, context in zip(bundle.packets, refs, strict=True):
        _unavailable(packet, context)
    attempts: list[Attempt] = []
    for packet, context in zip(bundle.packets, refs, strict=True):
        # Caller code may have changed input/evidence during an earlier call.
        bundle.validate()
        for previous in attempts:
            previous.validate()
        failure = None
        raw = None
        try:
            raw = transport(packet.body)
        except (OSError, TransportFailure) as error:
            raw = error.raw if isinstance(error, TransportFailure) else None
            try:
                message = str(error)
                message.encode("utf-8", errors="strict")
            except UnicodeError:
                message = type(error).__name__
            if not message.strip():
                message = type(error).__name__
            failure = Failure("transport", type(error).__name__, message)
        # Integrity and programmer errors propagate outside the optional-failure boundary.
        bundle.validate()
        if raw is not None and type(raw) is not bytes:
            raise TypeError("Transport must return complete raw NDJSON bytes")
        if failure is None:
            if raw is None:
                raise TypeError("Transport must return complete raw NDJSON bytes")
            try:
                outcome = generation.decode(packet, raw).outcome
            except generation.DecodeError as error:
                failure = Failure("decode", type(error).__name__, str(error))
                outcome = _unavailable(packet, context)
        else:
            outcome = _unavailable(packet, context)
        attempts.append(_attempt(packet, context, raw, failure, outcome))
    bundle.validate()
    for attempt in attempts:
        attempt.validate()
    ordered = tuple(attempts)
    note = _assemble(bundle, ordered)
    return Result(
        bundle,
        ordered,
        note,
        generation._digest([bundle.binding, [a.binding for a in ordered], note.binding]),
    )


def save(result: Result, store: Store) -> Saved:
    """Validate attempts and composition, then let Store exclusively publish a generation."""
    if type(result) is not Result:
        raise TypeError("Saving needs a workflow Result")
    result.validate()
    if not isinstance(cast(object, store), Store):
        raise TypeError("An explicit full-note Store is required")
    # Save failures, including after-publication ambiguity, always propagate to the caller.
    return store.save(result.note)
