"""Six explicitly AUTHORED full-note previews, with fresh-only offline export."""

# pyright: reportPrivateUsage=false

import argparse
import json
import os
from pathlib import Path
from typing import Any, cast

from . import full_note as full
from . import full_note_store as archive
from . import work_review as review
from . import work_review_examples as work_examples
from .generation import _json, _load
from .render import _escape, _literal

CASES = (
    "empty",
    "additional",
    "authored_longer_context",
    "unavailable_summary",
    "unavailable_decisions",
    "unavailable_work",
)
_BASES = {
    "empty": "empty",
    "additional": "additional",
    "authored_longer_context": "authored_longer_context",
    "unavailable_summary": "additional",
    "unavailable_decisions": "authored_longer_context",
    "unavailable_work": "empty",
}
NOTICE = (
    "> AUTHORED offline full-note example. No model generated this full note. "
    "No model-quality, semantic-capability or saved-effort evidence.\n\n"
)
_SUMMARIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "empty": ("Release timing and the rollback procedure were discussed.", ("T1", "T2", "T3")),
    "additional": ("Draft sending and review were discussed.", ("T1", "T2")),
    "authored_longer_context": (
        "The discussion covered an outline review, a sample invoice and a sample checklist.",
        ("T4", "T6", "T10", "T11"),
    ),
}


def frozen_snapshots() -> dict[str, full.Snapshot]:
    """Explicitly load all forty original complete inputs for mechanical checks only."""
    data = work_examples.PAIRS.read_bytes()
    if archive._hash(data) != work_examples.INPUT_HASH:
        raise ValueError("Frozen forty-input corpus changed")
    rows = cast(list[dict[str, Any]], json.loads(data))
    snapshots = {
        row["id"]: full.snapshot_from_data(
            {
                **row["meeting"],
                "transcript": row["transcript"],
                "handwritten_text": row["handwritten_text"],
            }
        )
        for row in rows
    }
    if len(rows) != 40 or len(snapshots) != 40:
        raise ValueError("Expected forty unchanged unique inputs")
    return snapshots


def load_examples() -> dict[str, full.FullNote]:
    """Author new records from unchanged sources and explicitly manual mappings."""
    frozen = frozen_snapshots()
    authored_work = work_examples.load_examples()
    snapshots = {
        "empty": frozen["empty"],
        "additional": frozen["additional"],
        "authored_longer_context": authored_work["authored_longer_context"].snapshot,
    }
    selections = {
        "empty": (("T1",), ("T2",)),  # New manual mapping; never a captured model reply.
        "additional": tuple(group.refs for group in authored_work["additional"].groups),
        "authored_longer_context": tuple(
            group.refs for group in authored_work["authored_longer_context"].groups
        ),
    }
    results: dict[str, full.FullNote] = {}
    for name in CASES:
        base = _BASES[name]
        snapshot = snapshots[base]
        generation = "AUTHORED-full-note-v1/" + name
        text, refs = _SUMMARIES[base]
        summary = full.prose(
            snapshot, generation, "summary", _json({"items": [{"text": text, "sources": refs}]})
        )
        decisions = full.prose(
            snapshot,
            generation,
            "decisions",
            _json(
                {
                    "items": [{"text": "Release Friday was agreed.", "sources": ["T3"]}]
                    if base == "empty"
                    else []
                }
            ),
        )
        packet = review.prepare(snapshot, generation)
        work = review.decode(packet, _json({"groups": selections[base]}))
        if name == "unavailable_summary":
            summary = full.unavailable(snapshot, generation, "summary", refs)
        elif name == "unavailable_decisions":
            decisions = full.unavailable(snapshot, generation, "decisions", ("T4", "T6", "T10"))
        elif name == "unavailable_work":
            work = review.host_unavailable(packet)
        results[name] = full.assemble(snapshot, generation, summary, decisions, work)
    return results


def preview(note: full.FullNote) -> str:
    return (
        NOTICE
        + (
            "> AUTHORED failure demonstration, not a passing coverage example.\n\n"
            if note.incomplete
            else ""
        )
        + full.render(note)
    )


def artifacts() -> dict[str, bytes]:
    """Build a reproducible authored packet; no file writes or model calls."""
    notes = load_examples()
    files = {
        name + ".md": (
            preview(note)
            + f"\n[Complete synthetic source](sources.md#{_BASES[name].replace('_', '-')})\n"
        ).encode("utf-8")
        for name, note in notes.items()
    }
    files["index.md"] = (
        "# AUTHORED full-note previews\n\n"
        + NOTICE
        + "Three normal and three unavailable-section demonstrations use unchanged familiar "
        "synthetic inputs. The longer source was previously Chief-authored and is not held out. "
        "Prose is newly authored here; work selections are explicitly manual mappings. "
        "Each combination has a new authored host identity. None is one actual model generation, "
        "an adapted captured reply, a passing quality result or production output.\n\n"
        + "\n".join(f"- [{name.replace('_', ' ')}]({name}.md)" for name in CASES)
        + "\n\n[Complete sources](sources.md) and [structured notes](results.json) are available "
        "for inspection. An annex cannot rescue omitted work. Original writing is separately "
        "attributed. The unavailable-work example intentionally demonstrates missing selection; "
        "prose remains independently usable. Relevance, source meaning, full-note model quality "
        "and owner editing benefit still need empirical assessment. No model or live metadata "
        "calls ran. Mechanical forty-input roundtrips are storage/structure checks only.\n"
    ).encode("utf-8")
    annex = ["# Complete synthetic sources", NOTICE]
    for name in CASES[:3]:
        snapshot = notes[name].snapshot
        annex.extend(
            (
                "## " + name.replace("_", "-"),
                _literal(snapshot.transcript),
                "### Original handwritten notes",
                f"Written by {_escape(snapshot.my_name)}; kept as supplied.",
                _literal(snapshot.handwritten_text),
            )
        )
    files["sources.md"] = ("\n\n".join(annex) + "\n").encode("utf-8")
    provenance = {
        "authored": True,
        "model_generated": False,
        "actual_full_note_model_generation": False,
        "model_quality_evidence": False,
        "semantic_capability_evidence": False,
        "saved_effort_evidence": False,
        "model_requests": 0,
    }
    files["results.json"] = (
        _json(
            {**provenance, "notes": {name: _load(full.dumps(note)) for name, note in notes.items()}}
        )
        + "\n"
    ).encode("utf-8")
    manifest = {
        **provenance,
        "version": 1,
        "kind": "AUTHORED-full-note-previews",
        "input_sha256": work_examples.INPUT_HASH,
        "authored_longer_input_sha256": work_examples.LONGER_HASH,
        "original_manual_work_mapping_sha256": work_examples.MAPPING_HASH,
        "production_persistence": False,
        "cases": {
            name: {
                "base": _BASES[name],
                "snapshot_id": note.snapshot.snapshot_id,
                "generation_id": note.generation_id,
                "binding": note.binding,
                "incomplete": note.incomplete,
                "summary_state": note.summary.state,
                "decisions_state": note.decisions.state,
                "work_state": note.work.state,
                "prose_origin": "New manual full-note prose, not captured model output",
                "work_origin": "New manual mapping"
                if _BASES[name] == "empty"
                else "Existing authored manual work mapping; new authored binding",
                "transcript_sha256": archive._hash(note.snapshot.transcript.encode("utf-8")),
                "writing_sha256": archive._hash(note.snapshot.handwritten_text.encode("utf-8")),
            }
            for name, note in notes.items()
        },
        "files": {name: archive._hash(data) for name, data in files.items()},
    }
    files["manifest.json"] = (_json(manifest) + "\n").encode("utf-8")
    return files


def write_previews(output: Path) -> None:
    """Export once to a fresh directory; retain an interrupted export without resuming."""
    files = artifacts()
    parent = archive._root(output.parent)
    try:
        if output.name in ("", ".", ".."):
            raise ValueError("Choose a fresh ordinary directory")
        os.mkdir(output.name, mode=0o700, dir_fd=parent)
        directory = os.open(output.name, archive._DIRECTORY, dir_fd=parent)
        try:
            for name, data in files.items():
                archive._write(directory, name, data)
            os.fsync(directory)
            archive._check_entry(parent, output.name, directory)
        finally:
            os.close(directory)
        os.fsync(parent)
    finally:
        os.close(parent)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--case", choices=CASES)
    mode.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    if args.output_dir is not None:
        write_previews(args.output_dir)
    else:
        print(preview(load_examples()[args.case]), end="")


if __name__ == "__main__":
    main()
