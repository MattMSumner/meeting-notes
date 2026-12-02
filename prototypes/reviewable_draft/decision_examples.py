"""Explicitly AUTHORED agreement and existing Work compositions; not model output."""

# pyright: reportPrivateUsage=false

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

from . import decision_review as review
from . import full_note as full
from . import work_review as work
from .generation import _invalid_constant, _json, _load, _unique
from .model import Snapshot
from .render import _escape, _literal

ROOT = Path(__file__).parent.parent.parent
PAIRS = ROOT / "evaluation/m10/v11/pairs.json"
INPUT_HASH = "d2c1fc42a6d6e59ad4fd766e226862d1f137e5cd1002b6984a94abcf2bc9d35f"
CASES = (
    "empty",
    "unilateral_only",
    "elliptical_acceptance",
    "qualified_agreement",
    "withdrawn_agreement",
)
NOTICE = (
    "> AUTHORED offline composition of possible agreement passages and existing Work. "
    "No model generated these selections. This is not a captured full note or a repair "
    "of the failed captured generation. No quality or saved-effort evidence.\n\n"
)


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def frozen_snapshots() -> dict[str, Snapshot]:
    """Read only the pinned synthetic forty-input corpus for mechanical checks."""
    raw = PAIRS.read_bytes()
    if _hash(raw) != INPUT_HASH:
        raise ValueError("Original synthetic inputs changed")
    rows = cast(
        list[dict[str, Any]],
        json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_constant),
    )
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
        raise ValueError("Expected forty distinct unchanged synthetic inputs")
    return snapshots


def _authored(title: str, turns: str, writing: str = "") -> Snapshot:
    return Snapshot(
        "AUTHORED synthetic " + title, "2026-12-02T09:00:00-05:00", ("Alex",), "Sam", turns, writing
    )


def load_examples() -> dict[str, tuple[review.Result, work.Result]]:
    """New manual mappings, never adapted or attributed to an actual model response."""
    proposal = "[00:00:00] Sam: Shall we release Friday?\n[00:00:05] Alex: Yes, agreed.\n"
    snapshots = {
        "empty": frozen_snapshots()["empty"],
        "unilateral_only": _authored(
            "individual undertakings",
            "[00:00:00] Sam: I will tag Friday.\n[00:00:05] Alex: I will check rollback.\n",
            "Release confirmed Friday in my own account.\n",
        ),
        "elliptical_acceptance": _authored("proposal and acceptance", proposal),
        "qualified_agreement": _authored(
            "qualified agreement",
            proposal
            + "[00:00:10] Sam: Only if the checks pass, and not before finance signs off.\n",
            "My planning note: Monday release.\n",
        ),
        "withdrawn_agreement": _authored(
            "withdrawn agreement",
            proposal + "[00:00:10] Alex: We withdraw that agreement to release Friday.\n",
        ),
    }
    mapping: dict[str, list[dict[str, object]]] = {
        "empty": [{"agreement": "T3", "context": []}],
        "unilateral_only": [],
        "elliptical_acceptance": [{"agreement": "T2", "context": ["T1"]}],
        "qualified_agreement": [{"agreement": "T2", "context": ["T1", "T3"]}],
        "withdrawn_agreement": [{"agreement": "T2", "context": ["T1", "T3"]}],
    }
    outputs: dict[str, tuple[review.Result, work.Result]] = {}
    for name in CASES:
        snapshot = snapshots[name]
        generation = "AUTHORED-decision-passages-v1/" + name
        decisions = review.decode(
            review.prepare(snapshot, generation), _json({"selections": mapping[name]})
        )
        groups = [["T1"], ["T2"]] if name in ("empty", "unilateral_only") else []
        work_result = work.decode(work.prepare(snapshot, generation), _json({"groups": groups}))
        outputs[name] = decisions, work_result
    return outputs


def compose(decisions: review.Result, work_result: work.Result) -> str:
    """Show the existing Work render and new section, with exact writing once."""
    if type(decisions) is not review.Result or type(work_result) is not work.Result:
        raise TypeError("Composition needs distinct decision and Work results")
    decisions.validate()
    work_result.validate()
    if (decisions.snapshot, decisions.generation_id) != (
        work_result.snapshot,
        work_result.generation_id,
    ):
        raise ValueError("Mixed complete snapshot or generation")
    snapshot = decisions.snapshot
    writing = (
        "\n\n".join(
            (
                "## Original handwritten notes",
                f"Written by {_escape(snapshot.my_name)}; kept as supplied.",
                _literal(snapshot.handwritten_text)
                if snapshot.handwritten_text
                else "No handwritten notes.",
            )
        )
        + "\n"
    )
    view = work.render_result(work_result)
    if not view.endswith(writing):
        raise ValueError("Existing Work presentation contract changed")
    return NOTICE + view[: -len(writing)] + review.render_section(decisions) + "\n" + writing


def artifacts() -> dict[str, bytes]:
    examples = load_examples()
    files = {
        name + ".md": (
            compose(decisions, work_result)
            + "\n[Complete synthetic source](sources.md#"
            + name.replace("_", "-")
            + ")\n"
        ).encode("utf-8")
        for name, (decisions, work_result) in examples.items()
    }
    files["index.md"] = (
        "# AUTHORED agreement passage previews\n\n"
        + NOTICE
        + "Five explicit manual selections exercise literal agreement roles and context. "
        "The empty fixture is unchanged: T3 is the release agreement, while T1 and T2 "
        "remain separate authored Work selections. The other four sources are new AUTHORED "
        "synthetic examples. A withdrawn agreement is shown with its withdrawal, without "
        "resolving currentness. Writing cannot establish spoken agreement.\n\n"
        + "\n".join(f"- [{name.replace('_', ' ')}]({name}.md)" for name in CASES)
        + "\n\n[Complete source annex](sources.md) and [structured records](results.json). "
        "An annex does not repair omitted context. These familiar development cases are "
        "not held out. Forty-input roundtrips establish mechanics only. This candidate "
        "has no full-note workflow/archive integration or live runner. All model and live "
        "metadata allowances remain CLOSED0.\n"
    ).encode("utf-8")
    annex = ["# AUTHORED complete synthetic sources", NOTICE]
    for name, (decisions, _) in examples.items():
        snapshot = decisions.snapshot
        annex.extend(
            (
                "## " + name.replace("_", "-"),
                "Unchanged original synthetic fixture."
                if name == "empty"
                else "New AUTHORED synthetic source.",
                "### Metadata",
                _literal(
                    _json(
                        {
                            key: value
                            for key, value in asdict(snapshot).items()
                            if key not in ("transcript", "handwritten_text")
                        }
                    )
                ),
                "### Complete speech",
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
        "saved_effort_evidence": False,
        "model_requests": 0,
        "live_metadata_calls": 0,
    }
    files["results.json"] = (
        _json(
            {
                **provenance,
                "version": 1,
                "records": {
                    name: {"decisions": _load(review.dumps(decisions)), "work": asdict(work_result)}
                    for name, (decisions, work_result) in examples.items()
                },
            }
        )
        + "\n"
    ).encode("utf-8")
    files["manifest.json"] = (
        _json(
            {
                **provenance,
                "version": 1,
                "kind": "AUTHORED-decision-passages",
                "input_sha256": INPUT_HASH,
                "cases": {
                    name: {
                        "snapshot_id": decisions.snapshot.snapshot_id,
                        "generation_id": decisions.generation_id,
                        "decision_binding": decisions.binding,
                        "work_binding": work_result.binding,
                        "source_origin": "Unchanged synthetic empty fixture"
                        if name == "empty"
                        else "New AUTHORED synthetic input",
                        "selection_origin": "New explicit manual mappings; never model output",
                    }
                    for name, (decisions, work_result) in examples.items()
                },
                "files": {name: _hash(data) for name, data in files.items()},
            }
        )
        + "\n"
    ).encode("utf-8")
    return files


def write_previews(output: Path) -> None:
    """Explicit export to a new directory only; no default or production destination."""
    files = artifacts()
    output.mkdir(mode=0o700)
    for name, data in files.items():
        with (output / name).open("xb") as stream:
            stream.write(data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    write_previews(args.output_dir)


if __name__ == "__main__":
    main()
