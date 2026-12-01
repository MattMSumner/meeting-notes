# pyright: reportPrivateUsage=false

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from . import full_note as full
from . import full_note_examples as examples
from . import full_note_store as archive
from . import work_review as review


def test_six_authored_examples_have_honest_complete_provenance_and_outcomes() -> None:
    notes = examples.load_examples()
    assert tuple(notes) == examples.CASES
    frozen = examples.frozen_snapshots()
    for name in ("empty", "additional"):
        assert notes[name].snapshot == frozen[name]
    for name, note in notes.items():
        assert note.generation_id == "AUTHORED-full-note-v1/" + name
        assert note.work.generation_id == note.summary.generation_id == note.decisions.generation_id
        assert note.incomplete == name.startswith("unavailable_")
        assert "AUTHORED" in examples.preview(note)
        assert "No model generated this full note" in examples.preview(note)
        assert full.loads(full.dumps(note)) == note
    assert notes["empty"].decisions.items[0].text == "Release Friday was agreed."
    assert notes["unavailable_summary"].summary.state == "unavailable"
    assert notes["unavailable_decisions"].decisions.state == "unavailable"
    assert notes["unavailable_work"].work.state == "unavailable"
    assert notes["unavailable_work"].decisions.items
    for name in ("authored_longer_context", "unavailable_decisions"):
        text = examples.preview(notes[name])
        assert "I will not review the outline." in text
        assert "not before next Tuesday, unless the mock finance team objects." in text
        assert "next week, after the dummy approval arrives." in text
        assert text.count(notes[name].snapshot.handwritten_text) == 1
    assert notes["unavailable_summary"].work.groups
    assert notes["unavailable_summary"].snapshot.handwritten_text in examples.preview(
        notes["unavailable_summary"]
    )


def test_authored_previews_reproduce_exactly_with_hashed_inputs_and_outputs(tmp_path: Path) -> None:
    output = tmp_path / "previews"
    examples.write_previews(output)
    generated = {file.name: file.read_bytes() for file in output.iterdir()}
    checked = Path(__file__).with_name("full-note-previews")
    assert generated == {file.name: file.read_bytes() for file in checked.iterdir()}
    manifest: Any = json.loads(generated["manifest.json"])
    assert manifest["authored"] is True
    for field in (
        "model_generated",
        "actual_full_note_model_generation",
        "model_quality_evidence",
        "semantic_capability_evidence",
        "saved_effort_evidence",
    ):
        assert manifest[field] is False
    assert manifest["model_requests"] == 0
    assert manifest["input_sha256"] == archive._hash(examples.work_examples.PAIRS.read_bytes())
    assert set(generated) == {*manifest["files"], "manifest.json"}
    for name, digest in manifest["files"].items():
        assert archive._hash(generated[name]) == digest
    saved = json.loads(generated["results.json"])
    for name, original in examples.load_examples().items():
        restored = full.loads(json.dumps(saved["notes"][name]))
        assert restored == original
        assert manifest["cases"][name]["binding"] == original.binding
        assert manifest["cases"][name]["writing_sha256"] == archive._hash(
            original.snapshot.handwritten_text.encode()
        )
    for name, data in generated.items():
        if name.endswith(".md"):
            assert "AUTHORED" in data.decode() and "No model" in data.decode()


@pytest.mark.parametrize("index", range(40))
def test_original_forty_inputs_mechanical_serialization_render_store_roundtrip(
    tmp_path: Path, index: int
) -> None:
    # Mechanical placeholders: no semantic-quality grade, model reply or coverage claim.
    snapshots = examples.frozen_snapshots()
    case = tuple(snapshots)[index]
    snapshot = snapshots[case]
    generation = "AUTHORED-mechanical40/" + case
    speech = next(source.id for source in snapshot.sources if source.kind == "transcript")
    summary = full.prose(snapshot, generation, "summary", '{"items":[]}')
    decisions = full.prose(snapshot, generation, "decisions", '{"items":[]}')
    work = review.decode(review.prepare(snapshot, generation), json.dumps({"groups": [[speech]]}))
    original = full.assemble(snapshot, generation, summary, decisions, work)
    restored = full.loads(full.dumps(original))
    assert restored == original and full.render(restored) == full.render(original)
    assert restored.snapshot == snapshot
    store = archive.Store(tmp_path)
    saved = store.save(restored)
    inspected = store.load(generation)
    assert inspected.note == original
    assert inspected.markdown_bytes == full.render(original).encode()
    assert not inspected.markdown_changed
    assert store.list_generations() == (saved,)
    assert inspected.note.snapshot.handwritten_text == snapshot.handwritten_text


@pytest.mark.parametrize("mode", ["directory", "edited", "file", "symlink", "dangling"])
def test_fresh_only_export_preserves_existing_work(tmp_path: Path, mode: str) -> None:
    output = tmp_path / "previews"
    if mode in ("directory", "edited"):
        examples.write_previews(output)
        if mode == "edited":
            (output / "additional.md").write_bytes(b"Owner edit\r\n")
        before = {file.name: file.read_bytes() for file in output.iterdir()}
    elif mode == "file":
        output.write_bytes(b"Owner file\r\n")
        before = output.read_bytes()
    else:
        target = tmp_path / "target"
        if mode == "symlink":
            target.mkdir()
        output.symlink_to(target)
        before = os.readlink(output)
    with pytest.raises(FileExistsError):
        examples.write_previews(output)
    if mode in ("directory", "edited"):
        assert {file.name: file.read_bytes() for file in output.iterdir()} == before
    elif mode == "file":
        assert output.read_bytes() == before
    else:
        assert os.readlink(output) == before


def test_export_rejects_parent_symlinks_and_traversal(tmp_path: Path) -> None:
    parent = tmp_path / "link"
    parent.symlink_to(tmp_path)
    for output in (parent / "new", tmp_path / ".." / tmp_path.name / "new"):
        with pytest.raises((ValueError, OSError)):
            examples.write_previews(output)
    assert not (tmp_path / "new").exists()


def test_cli_prints_or_exports_only_explicit_scratch_output(tmp_path: Path) -> None:
    environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    command = [sys.executable, "-m", "prototypes.reviewable_draft.full_note_examples"]
    shown = subprocess.run(
        [*command, "--case", "unavailable_summary"],
        capture_output=True,
        text=True,
        env=environment,
        check=True,
    )
    assert shown.stdout == examples.preview(examples.load_examples()["unavailable_summary"])
    output = tmp_path / "cli-export"
    exported = subprocess.run(
        [*command, "--output-dir", str(output)],
        capture_output=True,
        text=True,
        env=environment,
        check=True,
    )
    assert exported.stdout == "" and (output / "manifest.json").is_file()
    refused = subprocess.run(
        [*command, "--output-dir", str(output)], capture_output=True, env=environment
    )
    assert refused.returncode != 0


def test_imports_have_no_fixture_reads_network_or_writes() -> None:
    script = """
from unittest.mock import patch
with patch('pathlib.Path.read_bytes', side_effect=AssertionError('read')), \
     patch('pathlib.Path.write_bytes', side_effect=AssertionError('write')), \
     patch('socket.socket', side_effect=AssertionError('network')):
    import prototypes.reviewable_draft.full_note
    import prototypes.reviewable_draft.full_note_store
    import prototypes.reviewable_draft.full_note_examples
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    assert result.returncode == 0, result.stderr
