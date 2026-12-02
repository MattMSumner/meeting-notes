# pyright: reportPrivateUsage=false

import json
from dataclasses import replace
from pathlib import Path

import pytest

from . import decision_examples as examples
from . import decision_review as review
from . import work_review as work
from .test_decision_review import snapshot


def test_original_empty_fixture_uses_literal_t3_and_separate_t1_t2_work() -> None:
    decisions, work_result = examples.load_examples()["empty"]
    assert decisions.snapshot == examples.frozen_snapshots()["empty"]
    assert [(s.agreement, s.context) for s in decisions.selections] == [("T3", ())]
    assert [group.refs for group in work_result.groups] == [("T1",), ("T2",)]
    section = review.render_section(decisions)
    assert "Agreed, release Friday." in section
    assert "tag the release" not in section and "check the rollback" not in section
    assert "Tag the release Friday" not in section
    assert "UNVERIFIED" in section
    composed = examples.compose(decisions, work_result)
    assert composed.count("I will tag the release Friday.") == 1
    assert composed.count("Alex here. I will check the rollback procedure.") == 1
    assert composed.count("Agreed, release Friday.") == 1
    assert composed.count("## Original handwritten notes") == 1
    assert "AUTHORED" in composed and "not a captured full note" in composed


@pytest.mark.parametrize("anchor", ["T1", "T2"])
def test_wrong_but_structurally_legal_undertaking_anchor_remains_unverified(anchor: str) -> None:
    saved = examples.frozen_snapshots()["empty"]
    result = review.decode(
        review.prepare(saved, "deliberately-wrong"),
        json.dumps({"selections": [{"agreement": anchor, "context": []}]}),
    )
    assert result.state == "draft" and result.selections[0].agreement == anchor
    assert "UNVERIFIED" in review.render_result(result)
    assert "not verified or confirmed decisions" in review.render_result(result)


def test_unilateral_only_and_writing_confirmation_do_not_author_spoken_agreement() -> None:
    decisions, work_result = examples.load_examples()["unilateral_only"]
    assert not decisions.selections
    assert [group.refs for group in work_result.groups] == [("T1",), ("T2",)]
    assert "confirmed" in decisions.snapshot.handwritten_text
    rendered = examples.compose(decisions, work_result)
    assert "No passages selected. This does not establish absence of agreements." in rendered
    assert rendered.count(decisions.snapshot.handwritten_text) == 1
    assert "Written by Sam; kept as supplied." in rendered


def test_elliptical_proposal_conditions_and_withdrawals_keep_full_context() -> None:
    records = examples.load_examples()
    for name in ("elliptical_acceptance", "qualified_agreement", "withdrawn_agreement"):
        decisions, work_result = records[name]
        selection = decisions.selections[0]
        assert selection.agreement == "T2"
        assert selection.context == (("T1",) if name == "elliptical_acceptance" else ("T1", "T3"))
        section = review.render_section(decisions)
        assert section.index("Shall we release Friday?") < section.index("Yes, agreed.")
        for source in decisions.snapshot.sources:
            if source.kind == "transcript":
                assert source.text in section
        if name == "qualified_agreement":
            assert "Only if the checks pass, and not before finance signs off." in section
            assert decisions.snapshot.handwritten_text not in section
        if name == "withdrawn_agreement":
            assert "We withdraw that agreement to release Friday." in section
        assert "UNVERIFIED" in examples.compose(decisions, work_result)


def test_structurally_valid_unaccepted_request_is_not_semantically_graded() -> None:
    saved = replace(
        snapshot(),
        transcript="[00:00:00] Sam: Please tag Friday.\n[00:00:05] Alex: Thanks.\n",
        handwritten_text="Confirmed in writing only.",
    )
    prepared = review.prepare(saved, "manual-negative")
    empty = review.decode(prepared, '{"selections":[]}')
    wrong = review.decode(prepared, '{"selections":[{"agreement":"T2","context":["T1"]}]}')
    assert not empty.selections
    assert "UNVERIFIED" in review.render_result(wrong)
    # Both are legal records. Only independent meaning review can evaluate the selection.


def test_composition_rejects_mixed_and_forged_work_and_decision_records() -> None:
    decisions, original_work = examples.load_examples()["empty"]
    other = work.decode(work.prepare(decisions.snapshot, "other-generation"), '{"groups":[]}')
    with pytest.raises(ValueError, match="Mixed"):
        examples.compose(decisions, other)
    changed = replace(decisions.snapshot, handwritten_text="Changed")
    other = work.decode(work.prepare(changed, decisions.generation_id), '{"groups":[]}')
    with pytest.raises(ValueError, match="Mixed"):
        examples.compose(decisions, other)
    for target, attribute, value in (
        (original_work.groups[0], "refs", ("T3",)),
        (decisions.selections[0], "agreement", "T1"),
    ):
        object.__setattr__(target, attribute, value)
        with pytest.raises(ValueError):
            examples.compose(decisions, original_work)


def test_authored_packet_is_deterministic_complete_and_hash_verified() -> None:
    artifacts = examples.artifacts()
    assert examples.artifacts() == artifacts
    assert set(artifacts) == {
        "index.md",
        "sources.md",
        "results.json",
        "manifest.json",
        *(name + ".md" for name in examples.CASES),
    }
    manifest = json.loads(artifacts["manifest.json"])
    for name, digest in manifest["files"].items():
        assert examples._hash(artifacts[name]) == digest
    records = json.loads(artifacts["results.json"])
    assert manifest["authored"] is True and records["authored"] is True
    assert manifest["model_generated"] is False
    assert manifest["actual_full_note_model_generation"] is False
    assert manifest["model_quality_evidence"] is False
    assert manifest["saved_effort_evidence"] is False
    assert manifest["model_requests"] == manifest["live_metadata_calls"] == 0
    for name, (decisions, work_result) in examples.load_examples().items():
        saved = records["records"][name]
        assert review.loads(json.dumps(saved["decisions"])) == decisions
        assert saved["work"]["binding"] == work_result.binding
        assert saved["work"]["snapshot"]["transcript"] == decisions.snapshot.transcript
        assert decisions.snapshot.transcript in artifacts["sources.md"].decode()
        assert decisions.snapshot.handwritten_text in artifacts["sources.md"].decode()
        assert "AUTHORED" in artifacts[name + ".md"].decode()
        assert (
            artifacts[name + ".md"]
            == (Path(__file__).parent / "decision-previews" / (name + ".md")).read_bytes()
        )
    for name, data in artifacts.items():
        assert (Path(__file__).parent / "decision-previews" / name).read_bytes() == data


def test_explicit_fresh_only_export_and_frozen_input_tampering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "authored"
    examples.write_previews(destination)
    expected = examples.artifacts()
    assert {path.name: path.read_bytes() for path in destination.iterdir()} == expected
    with pytest.raises(FileExistsError):
        examples.write_previews(destination)
    bad = tmp_path / "pairs.json"
    bad.write_bytes(examples.PAIRS.read_bytes() + b" ")
    monkeypatch.setattr(examples, "PAIRS", bad)
    with pytest.raises(ValueError, match="inputs changed"):
        examples.frozen_snapshots()
