"""One offline full note: structure and provenance, without judging source meaning."""

# pyright: reportPrivateUsage=false
# Reuse the historical pure records/helpers without changing their contracts.

from dataclasses import asdict, dataclass
from typing import Any, Literal, cast

from . import work_review as review
from .generation import _json, _load, _object
from .model import Item, Section, Snapshot
from .render import _escape, _label, _literal, _source

ProseKind = Literal["summary", "decisions"]
VERSION = 1


def _fields(value: object, names: str) -> dict[str, Any]:
    data = _object(value)
    if set(data) != set(names.split()):
        raise ValueError(f"Expected exactly: {names}")
    return data


def _array(value: object) -> list[Any]:
    if type(value) is not list:
        raise ValueError("Expected a JSON array")
    return cast(list[Any], value)


def _strings(value: object) -> tuple[str, ...]:
    items = _array(value)
    if any(type(item) is not str for item in items):
        raise ValueError("Expected only strings")
    return tuple(items)


def snapshot_data(snapshot: Snapshot) -> dict[str, Any]:
    review._snapshot(snapshot)
    return asdict(snapshot)


def snapshot_from_data(value: object) -> Snapshot:
    data = _fields(value, "title started_at attendees my_name transcript handwritten_text")
    return Snapshot(
        data["title"],
        data["started_at"],
        _strings(data["attendees"]),
        data["my_name"],
        data["transcript"],
        data["handwritten_text"],
    )


def _section(value: object) -> Section:
    data = _fields(value, "kind state snapshot_id generation_id items notice review_sources")
    items: list[Item] = []
    for raw in _array(data["items"]):
        item = _fields(raw, "text sources")
        items.append(Item(item["text"], _strings(item["sources"])))
    return Section(
        data["kind"],
        data["state"],
        data["snapshot_id"],
        data["generation_id"],
        tuple(items),
        data["notice"],
        _strings(data["review_sources"]),
    )


def prose(snapshot: Snapshot, generation_id: str, kind: ProseKind, content: str) -> Section:
    """Decode a complete items-only response; host outcomes are separate operations."""
    review._snapshot(snapshot)
    review._identity(generation_id)
    if kind not in ("summary", "decisions") or type(kind) is not str:
        raise ValueError("Expected summary or decisions")
    if type(content) is not str:
        raise TypeError("Prose content must be JSON text")
    data = _fields(_load(content), "items")
    section = _section(
        {
            "kind": kind,
            "state": "draft",
            "snapshot_id": snapshot.snapshot_id,
            "generation_id": generation_id,
            "items": data["items"],
            "notice": "",
            "review_sources": [],
        }
    )
    _validate_section(snapshot, generation_id, section, kind)
    return section


def unavailable(
    snapshot: Snapshot, generation_id: str, kind: ProseKind, refs: tuple[str, ...]
) -> Section:
    """Host-owned failure with focused context and no accepted prose."""
    review._snapshot(snapshot)
    review._identity(generation_id)
    if kind not in ("summary", "decisions") or type(kind) is not str:
        raise ValueError("Expected summary or decisions")
    section = Section(
        kind,
        "unavailable",
        snapshot.snapshot_id,
        generation_id,
        (),
        "This analysis could not be supplied. Review the saved source context.",
        refs,
    )
    _validate_section(snapshot, generation_id, section, kind)
    return section


def _validate_section(
    snapshot: Snapshot, generation_id: str, section: Section, kind: ProseKind
) -> None:
    if type(section) is not Section:
        raise TypeError("Full-note prose needs Section records")
    section.validate()
    if (section.kind, section.snapshot_id, section.generation_id) != (
        kind,
        snapshot.snapshot_id,
        generation_id,
    ):
        raise ValueError("Prose belongs to a different section, snapshot or generation")
    speech = {source.id for source in snapshot.sources if source.kind == "transcript"}
    for ref in (*section.review_sources, *(ref for item in section.items for ref in item.sources)):
        if ref not in speech:
            raise ValueError("Spoken prose must cite speech in this snapshot")


def _data(note: "FullNote") -> dict[str, Any]:
    return {
        "version": VERSION,
        "snapshot": snapshot_data(note.snapshot),
        "generation_id": note.generation_id,
        "summary": asdict(note.summary),
        "decisions": asdict(note.decisions),
        "work": {
            "snapshot_id": note.work.snapshot_id,
            "generation_id": note.work.generation_id,
            "groups": [asdict(group) for group in note.work.groups],
            "state": note.work.state,
            "binding": note.work.binding,
        },
    }


@dataclass(frozen=True, slots=True)
class FullNote:
    snapshot: Snapshot
    generation_id: str
    summary: Section
    decisions: Section
    work: review.Result
    binding: str

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        review._snapshot(self.snapshot)
        review._identity(self.generation_id)
        _validate_section(self.snapshot, self.generation_id, self.summary, "summary")
        _validate_section(self.snapshot, self.generation_id, self.decisions, "decisions")
        if type(self.work) is not review.Result:
            raise TypeError("Full-note work needs a Result")
        self.work.validate()
        if (
            self.work.snapshot != self.snapshot
            or self.work.snapshot_id != self.snapshot.snapshot_id
            or self.work.generation_id != self.generation_id
        ):
            raise ValueError("Work belongs to a different complete snapshot or generation")
        if type(self.binding) is not str or self.binding != review._digest(_data(self)):
            raise ValueError("Full-note content binding changed")

    @property
    def incomplete(self) -> bool:
        self.validate()
        return (
            self.summary.state == "unavailable"
            or self.decisions.state == "unavailable"
            or self.work.state != "draft"
        )


def assemble(
    snapshot: Snapshot,
    generation_id: str,
    summary: Section,
    decisions: Section,
    work: review.Result,
) -> FullNote:
    """Bind independently validated sections from exactly one host generation."""
    # Compute only after validating nested values, including object-level forgery.
    review._snapshot(snapshot)
    review._identity(generation_id)
    _validate_section(snapshot, generation_id, summary, "summary")
    _validate_section(snapshot, generation_id, decisions, "decisions")
    if type(work) is not review.Result:
        raise TypeError("Full-note work needs a Result")
    work.validate()
    data = {
        "version": VERSION,
        "snapshot": snapshot_data(snapshot),
        "generation_id": generation_id,
        "summary": asdict(summary),
        "decisions": asdict(decisions),
        "work": {
            "snapshot_id": work.snapshot_id,
            "generation_id": work.generation_id,
            "groups": [asdict(group) for group in work.groups],
            "state": work.state,
            "binding": work.binding,
        },
    }
    return FullNote(snapshot, generation_id, summary, decisions, work, review._digest(data))


def dumps(note: FullNote) -> str:
    if type(note) is not FullNote:
        raise TypeError("Serialization needs a FullNote")
    note.validate()
    return _json({**_data(note), "binding": note.binding}) + "\n"


def loads(content: str) -> FullNote:
    if type(content) is not str:
        raise TypeError("Full-note content must be JSON text")
    data = _fields(_load(content), "version snapshot generation_id summary decisions work binding")
    if type(data["version"]) is not int or data["version"] != VERSION:
        raise ValueError("Unsupported full-note version")
    snapshot = snapshot_from_data(data["snapshot"])
    raw = _fields(data["work"], "snapshot_id generation_id groups state binding")
    groups: list[review.Group] = []
    for value in _array(raw["groups"]):
        group = _fields(value, "snapshot_id generation_id refs binding")
        groups.append(
            review.Group(
                group["snapshot_id"],
                group["generation_id"],
                _strings(group["refs"]),
                group["binding"],
            )
        )
    work = review.Result(
        snapshot,
        raw["snapshot_id"],
        raw["generation_id"],
        tuple(groups),
        raw["state"],
        raw["binding"],
    )
    return FullNote(
        snapshot,
        data["generation_id"],
        _section(data["summary"]),
        _section(data["decisions"]),
        work,
        data["binding"],
    )


def render(note: FullNote) -> str:
    """Readable prose and complete work turns, with writing copied separately once."""
    if type(note) is not FullNote:
        raise TypeError("Rendering needs a FullNote")
    note.validate()
    snapshot = note.snapshot
    sources = {source.id: source for source in snapshot.sources if source.kind == "transcript"}
    cited: dict[str, int] = {}

    def citations(refs: tuple[str, ...]) -> str:
        for ref in refs:
            cited.setdefault(ref, len(cited) + 1)
        return "Sources: " + "; ".join(f"{cited[ref]} — {_label(sources[ref])}" for ref in refs)

    out = [
        f"# {_escape(snapshot.title)}",
        "**AI draft — review required**",
        "Review the suggestions and their source context before using this note.",
    ]
    if note.incomplete:
        out.append(
            "**Incomplete draft.** Some analysis is incomplete or unavailable. "
            "Independent valid sections and original writing remain below; "
            "other work may be missing."
        )
    out.extend(
        (
            f"Started: {_escape(snapshot.started_at)}",
            "Attendees: "
            + (", ".join(_escape(name) for name in snapshot.attendees) or "Not supplied"),
        )
    )
    for title, section in (
        ("Summary / key points", note.summary),
        ("Suggested decisions", note.decisions),
    ):
        status = {
            "draft": "Draft",
            "needs_review": "Needs review",
            "unavailable": "Unavailable",
        }[section.state]
        out.extend((f"## {title}", f"**{status} — review required**"))
        if section.notice:
            out.append(_escape(section.notice))
        for item in section.items:
            out.extend((f"- {_escape(item.text)}", "  " + citations(item.sources)))
        if not section.items and section.state == "draft":
            out.append("No suggestions supplied.")
        if section.review_sources:
            out.append("Context to review: " + citations(section.review_sources))
    out.extend(
        (
            "## Work passages",
            f"**{note.work.state.capitalize()} — review required**",
            "Check what is still current before writing or promoting tasks. "
            "These are complete source turns, including any supplied proposals, "
            "withdrawals and conditions.",
        )
    )
    if note.work.state == "unavailable":
        out.append(
            "**Passage selection unavailable.** No passages could be accepted. "
            "This does not establish absence of work; the saved input remains complete."
        )
    elif note.work.state == "incomplete":
        out.append("**Incomplete selection.** Other work or context may be missing.")
    if note.work.groups:
        out.append(
            "\n\n---\n\n".join(
                "\n\n".join(_source(sources[ref]) for ref in group.refs)
                for group in note.work.groups
            )
        )
    elif note.work.state != "unavailable":
        out.append("No passages selected. This does not establish absence of work.")
    if cited:
        out.append("## Source excerpts for prose")
        for ref, number in cited.items():
            out.append(f"### Source {number}\n\n{_source(sources[ref])}")
    out.extend(
        (
            "## Original handwritten notes",
            f"Written by {_escape(snapshot.my_name)}; kept as supplied.",
            _literal(snapshot.handwritten_text)
            if snapshot.handwritten_text
            else "No handwritten notes.",
        )
    )
    return "\n\n".join(out) + "\n"
