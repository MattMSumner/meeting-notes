"""Offline schema-grounded capture and required Chief gates; no model or HTTP calls."""

# pyright: reportPrivateUsage=false

import json
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from . import work_review_broader as p
from .test_runtime_probe import event, git, line, read

REAL_ROOT = p.ROOT


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "source"
    root.mkdir()
    for name in p.NAMES:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((REAL_ROOT / name).read_bytes())
    git(root, "init", "-q")
    git(root, "add", ".")
    git(
        root,
        "-c",
        "user.name=Synthetic",
        "-c",
        "user.email=synthetic@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "Synthetic retention source",
    )
    monkeypatch.setattr(p, "ROOT", root)
    return root


@pytest.fixture
def frozen(source: Path, tmp_path: Path) -> tuple[Path, str]:
    output = tmp_path / "freeze"
    return output, p.freeze(output, dict(p.IDENTITY))


class HTTP:
    def __init__(self) -> None:
        self.now = 0.0
        self.calls: list[tuple[str, str, float]] = []
        self.posts: list[bytes] = []
        self.raw = line(event('{"groups":[]}', done=True))
        self.raws: list[bytes] = []
        self.failure = ""
        self.identity = dict(p.IDENTITY)
        self.hook: Callable[[str, Path], None] = lambda _endpoint, _directory: None

    def clock(self) -> float:
        return self.now

    def exchange(
        self,
        method: str,
        endpoint: str,
        request: Path | None,
        directory: Path,
        deadline: float,
        pin: str | None,
    ) -> dict[str, Any]:
        self.calls.append((method, endpoint, deadline - self.now))
        directory.mkdir(parents=True, exist_ok=False)
        self.hook(endpoint, directory)
        if endpoint == "/api/chat":
            assert request is not None
            data = request.read_bytes()
            assert (
                p._hash(data)
                == pin
                == read(p.ROOT / (p.PROPOSAL + "schedule.json"))["slots"][len(self.posts)][
                    "request_sha256"
                ]
            )
            # A durable conservative attempt must precede the launch, for every case.
            assert read(directory.parent / "attempt.json")["possibly_sent"] is True
            self.posts.append(data)
            raw = self.raws[len(self.posts) - 1] if self.raws else self.raw
        elif endpoint == "/api/version":
            raw = p._bytes(dict(version=self.identity["version"]))
        elif endpoint == "/api/tags":
            raw = p._bytes(
                dict(models=[dict(name=self.identity["model"], digest=self.identity["digest"])])
            )
        else:
            assert endpoint == "/api/show" and method == "POST" and request is not None
            assert request.read_bytes() == p.http.SHOW and pin == p._hash(p.http.SHOW)
            raw = p._bytes(
                {k: self.identity[k] for k in ("capabilities", "thinking", "parameters")}
            )
        (directory / "body.raw").write_bytes(raw)
        (directory / "chunks.jsonl").write_bytes(
            line(dict(offset=0, length=len(raw), seconds=0.01))
        )
        p._save(directory / "headers.json", dict(status=200, headers=[]))
        state: dict[str, Any] = dict(error=None, returncode=0, timed_out=False)
        self.now += 0.1
        if endpoint == "/api/chat" and self.failure:
            state.update(error="Synthetic " + self.failure, returncode=1)
            if self.failure == "timeout":
                self.now = deadline
                state.update(timed_out=True, killed=True, reaped=True)
        p._save(directory / "exchange.json", state)
        if endpoint == "/api/chat" and self.failure == "interrupt":
            raise KeyboardInterrupt
        return state


@pytest.fixture
def http() -> HTTP:
    return HTTP()


def accepted(_slot: str, _result: p.review.Result, _deadline: float) -> dict[str, Any]:
    return dict(critical=False, assessment="Authored test host verdict; not model-quality evidence")


def run(frozen: tuple[Path, str], http: HTTP) -> dict[str, Any]:
    return p._run(
        *frozen[:1], "Authored offline approval", frozen[1], http.exchange, http.clock, accepted
    )


def test_depth_one_and_unchanged_descendant_use_only_committed_files(
    source: Path,
    frozen: tuple[Path, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    git(
        source,
        "-c",
        "user.name=Synthetic",
        "-c",
        "user.email=synthetic@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--allow-empty",
        "-qm",
        "Publish freeze",
    )
    p._validate(*frozen)
    shallow = tmp_path / "shallow"
    subprocess.check_output(
        ["git", "clone", "--quiet", "--depth=1", source.as_uri(), str(shallow)],
        stderr=subprocess.PIPE,
    )
    assert git(shallow, "rev-parse", "--is-shallow-repository").strip() == b"true"
    monkeypatch.setattr(p, "ROOT", shallow)
    output = tmp_path / "shallow-freeze"
    p._validate(output, p.freeze(output, dict(p.IDENTITY)))


def test_import_and_pure_preparation_cannot_connect() -> None:
    script = """import socket
socket.socket.connect = lambda *a, **k: (_ for _ in ()).throw(AssertionError("No network"))
socket.create_connection = socket.socket.connect
from prototypes.reviewable_draft import work_review_broader as p
source = {name: (p.ROOT / name).read_bytes() for name in p.NAMES}
files, packets = p._files(source, p._identity(p.IDENTITY), "work-review-broader-" + "a" * 32)
assert len(packets) == 16
"""
    subprocess.check_output([sys.executable, "-c", script], cwd=REAL_ROOT, stderr=subprocess.PIPE)


@pytest.mark.parametrize("failure", ["exception", "timeout", "interrupt", "save", "late_save"])
def test_callback_and_assessment_save_failures_stop_after_saved_render(
    frozen: tuple[Path, str],
    http: HTTP,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    save = p._save

    def assess(slot: str, result: p.review.Result, deadline: float) -> dict[str, Any]:
        if failure == "exception":
            raise OSError("Authored host failure")
        if failure == "interrupt":
            raise KeyboardInterrupt("Authored host interrupt")
        if failure == "timeout":
            http.now = deadline
        return accepted(slot, result, deadline)

    def save_review(path: Path, value: object) -> None:
        if path.name == "meaning-review.json" and failure == "save":
            raise OSError("Authored review save failure")
        save(path, value)
        if path.name == "meaning-review.json" and failure == "late_save":
            http.now = 3601

    monkeypatch.setattr(p, "_save", save_review)
    if failure == "interrupt":
        with pytest.raises(KeyboardInterrupt, match="Authored host interrupt"):
            p._run(frozen[0], "Authored approval", frozen[1], http.exchange, http.clock, assess)
        final = read(frozen[0] / "results/manifest.json")["accounting"]
    else:
        final = p._run(
            frozen[0],
            "Authored approval",
            frozen[1],
            http.exchange,
            http.clock,
            assess,
        )["accounting"]
    assert not final["capture_complete"] and len(http.posts) == 1
    assert final["unsent"] == list(p.SLOTS[1:])
    assert (frozen[0] / "results" / p.SLOTS[0] / "work-review.md").exists()


def test_earlier_http_import_keeps_its_independent_source_baseline(source: Path) -> None:
    script = """from pathlib import Path
import subprocess
from prototypes.reviewable_draft import _work_review_broader_http as http
path = Path(http.__file__)
original = http.LOADED_SOURCE_SHA256
path.write_bytes(path.read_bytes() + b"\\n# Authored changed helper source\\n")
subprocess.check_output(["git", "add", "."])
subprocess.check_output(["git", "-c", "user.name=Synthetic", "-c",
    "user.email=synthetic@example.invalid", "-c", "commit.gpgsign=false",
    "commit", "-qm", "Authored helper source change"])
from prototypes.reviewable_draft import work_review_broader as probe
assert probe.LOADED[probe.HERE + "_work_review_broader_http.py"] == original
try:
    probe._source()
except ValueError as error:
    assert "Imported source drift" in str(error)
else:
    raise AssertionError("Earlier import baseline was refreshed")
"""
    subprocess.check_output(
        [sys.executable, "-B", "-c", script], cwd=source, stderr=subprocess.PIPE
    )


def test_whole_snapshots_all_wires_and_distinct_repeat_bindings(frozen: tuple[Path, str]) -> None:
    output, pin = frozen
    manifest, packets = p._validate(output, pin)
    schedule = read(REAL_ROOT / (p.PROPOSAL + "schedule.json"))["slots"]
    inputs = read(REAL_ROOT / (p.PROPOSAL + "inputs.json"))["cases"]
    settings = manifest["settings"]
    assert (settings["requests"], settings["unique_cases"], settings["seconds"]) == (16, 13, 3600)
    assert (
        settings["per_generation_seconds"],
        settings["per_metadata_seconds"],
        settings["retries"],
    ) == (180, 10, 0)
    assert json.loads((output / "schedule.json").read_bytes()) == schedule
    assert (
        len(packets)
        == len({v.binding for v in packets})
        == len({v.generation_id for v in packets})
        == 16
    )
    assert len({v.snapshot.snapshot_id for v in packets}) == 13
    assert p.LOADED.items() >= p.baseline.LOADED.items()
    assert p._inventory(output) == {**manifest["files"], "manifest.json": pin}
    bindings = read(output / "bindings.json")
    bodies: dict[str, bytes] = {}
    for item, packet in zip(schedule, packets, strict=True):
        case, slot = item["case"], item["slot"]
        saved = read(output / f"snapshots/{slot}.json")[case]
        assert saved == inputs[case]["snapshot"]
        assert packet.snapshot.transcript == saved["transcript"]
        assert packet.snapshot.handwritten_text == saved["handwritten_text"]
        assert packet.generation_id == manifest["generation_id"] + "/" + slot
        assert bindings[slot].items() >= item.items()
        wire = p._read(output, f"requests/{slot}.json")
        assert p._hash(wire) == item["request_sha256"]
        original = packet.payload()
        body = p._load(wire)
        appendix = (
            p.PROMPT_PREFIX
            + json.dumps(
                original["format"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            + "\n"
        )
        assert body["messages"][0]["content"] == original["messages"][0]["content"] + appendix
        body["messages"][0]["content"] = original["messages"][0]["content"]
        assert body.pop("model") == p.http.MODEL
        assert body.pop("think") is True and body.pop("stream") is True
        assert body.pop("options") == dict(temperature=1, num_ctx=32768, num_predict=4096)
        assert body == original
        assert set(p._load(body["messages"][1]["content"].encode())) == {"meeting", "speech"}
        assert all(
            source["id"].startswith("T")
            for source in p._load(body["messages"][1]["content"].encode())["speech"]
        )
        if case in bodies:
            assert wire == bodies[case]
        bodies[case] = wire
    assert len(bodies) == 13
    assert [row["planned_repeat"] for row in schedule] == [False] * 13 + [True] * 3
    assert [len(v.snapshot.sources) for v in packets][11] == 30
    with pytest.raises(FileExistsError):
        p.freeze(output, dict(p.IDENTITY))


def test_every_empty_render_including_final_requires_review_and_keeps_quality_separate(
    frozen: tuple[Path, str],
    http: HTTP,
) -> None:
    reviewed: list[str] = []

    def assess(slot: str, result: p.review.Result, deadline: float) -> dict[str, Any]:
        assert slot == p.SLOTS[len(reviewed)]
        assert len(http.posts) == len(reviewed) + 1
        assert result.groups == ()
        directory = frozen[0] / "results" / slot
        assert read(directory / "result.json")["binding"] == result.binding
        assert (directory / "work-review.md").read_text() == p.review.render_result(result)
        reviewed.append(slot)
        return dict(
            critical=False,
            assessment="Noncritical relevance finding; this observation fails its criterion",
        )

    returned = p._run(frozen[0], "Offline approval", frozen[1], http.exchange, http.clock, assess)
    final = returned["accounting"]
    assert reviewed == final["reviewed"] == final["rendered"] == list(p.SLOTS)
    assert len(http.calls) == 112 and len(http.posts) == 16
    assert final["capture_complete"] and final["answer_complete"] and final["review_complete"]
    assert (
        not final["automated_quality_pass"] and "separate all-criteria" in final["quality_status"]
    )
    assert final["counts"]["attempted"] == 16 and not final["unsent"]
    assert final["observations_by_case"]["fresh_long_context"] == [p.SLOTS[11], p.SLOTS[15]]
    seal = read(frozen[0] / "results/manifest.json")
    assert final == seal["accounting"] and final["authoritative"]
    assert seal["files"] == {
        k: v for k, v in p._inventory(frozen[0] / "results").items() if k != "manifest.json"
    }
    assert read(frozen[0] / "results/final.json")["authoritative"] is False
    for row in final["slots"]:
        assert row == read(frozen[0] / "results" / row["slot"] / "outcome.json")
        attempt = read(frozen[0] / "results" / row["slot"] / "attempt.json")
        for key in (
            "slot",
            "case",
            "observation",
            "planned_repeat",
            "generation_id",
            "snapshot_id",
            "prepared_binding",
            "request_sha256",
        ):
            assert attempt[key] == row[key]
    assert returned["post_seal_observation"]["completion_eligible"]
    with pytest.raises(FileExistsError):
        run(frozen, http)


@pytest.mark.parametrize(
    "target",
    [
        "proposal",
        "criteria",
        "authorization",
        "preparation",
        "source",
        "helper",
        "unsent_request",
        "repeat_snapshot",
        "repeat_binding",
        "hidden_proposal",
        "hidden_freeze",
    ],
)
def test_drift_in_any_input_or_unsent_repeat_blocks_all_launches(
    source: Path,
    frozen: tuple[Path, str],
    http: HTTP,
    target: str,
) -> None:
    output, _pin = frozen
    paths = dict(
        proposal=source / (p.PROPOSAL + "inputs.json"),
        criteria=source / p.CRITERIA,
        authorization=source / p.AUTHORIZATION,
        preparation=source / p.PREPARATION,
        source=source / (p.HERE + "work_review_schema.py"),
        helper=source / p.RUNTIME[-1],
        unsent_request=output / f"requests/{p.SLOTS[15]}.json",
        repeat_snapshot=output / f"snapshots/{p.SLOTS[14]}.json",
        repeat_binding=output / "bindings.json",
        hidden_proposal=source / (p.PROPOSAL + ".hidden"),
        hidden_freeze=output / ".hidden",
    )
    paths[target].write_bytes(b"Synthetic drift")
    final = run(frozen, http)["accounting"]
    assert not http.calls and final["possibly_sent"] == 0 and final["unsent"] == list(p.SLOTS)
    assert not final["capture_complete"]


@pytest.mark.parametrize(
    "field",
    [
        "transcript",
        "writing",
        "sources",
        "snapshot_id",
        "source_file",
        "source_pin",
        "provenance",
        "fresh",
        "longer",
        "original",
    ],
)
def test_reconstruction_checks_all_redundant_snapshot_and_provenance_fields(field: str) -> None:
    source = {name: (REAL_ROOT / name).read_bytes() for name in p.NAMES}
    name = p.PROPOSAL + "inputs.json"
    data = p._load(source[name])
    row = data["cases"]["fresh_independent_tasks"]
    if field == "writing":
        row["snapshot"]["handwritten_text"] += "changed"
    elif field == "transcript":
        row["snapshot"]["transcript"] += "changed"
    elif field == "sources":
        row["snapshot"]["sources"][-1]["text"] += "changed"
    elif field == "snapshot_id":
        row["snapshot"]["snapshot_id"] = "f" * 64
    elif field == "source_file":
        row["source_file"] = p.d.INPUT
    elif field == "source_pin":
        row["source_file_sha256"] = "f" * 64
    elif field == "provenance":
        row["provenance"] = "held out"
    else:
        name = {
            "fresh": p.PROPOSAL + "fresh-cases.json",
            "longer": p.HERE + "work-review-proposal/authored-longer-input.json",
            "original": p.d.INPUT,
        }[field]
        raw = json.loads(source[name])
        if field == "fresh":
            raw["cases"][0]["snapshot"]["handwritten_text"] = "changed"
        elif field == "longer":
            raw["snapshot"]["authored_longer_context"]["sources"][-1]["text"] = "changed"
        else:
            raw[0]["transcript"] += "changed"
        data = raw
    source[name] = p._bytes(data)
    with pytest.raises(ValueError):
        p._snapshots(source)


@pytest.mark.parametrize("bad_slot", [0, 13, 15])
@pytest.mark.parametrize("kind", ["critical", "length", "technical", "over_cap"])
def test_failures_stop_at_first_or_later_repeat_without_an_extra_launch(
    frozen: tuple[Path, str],
    http: HTTP,
    bad_slot: int,
    kind: str,
) -> None:
    terminal = event('{"groups":[]}', done=True)
    if kind == "length":
        terminal["done_reason"] = "length"
    if kind == "over_cap":
        terminal["eval_count"] = 4097
    http.raws = [http.raw] * 16
    http.raws[bad_slot] = b"\xff\n" if kind == "technical" else line(terminal)
    reviewed: list[str] = []

    def assess(slot: str, result: p.review.Result, deadline: float) -> dict[str, Any]:
        reviewed.append(slot)
        return dict(
            critical=kind == "critical" and slot == p.SLOTS[bad_slot],
            assessment="Synthetic verdict",
        )

    final = p._run(frozen[0], "Offline approval", frozen[1], http.exchange, http.clock, assess)[
        "accounting"
    ]
    assert len(http.posts) == bad_slot + 1
    assert reviewed == list(p.SLOTS[: bad_slot + (kind == "critical")])
    assert final["unsent"] == list(p.SLOTS[bad_slot + 1 :])
    assert final["failed"] == ([] if kind == "length" else [p.SLOTS[bad_slot]])
    assert final["length_censored"] == ([p.SLOTS[bad_slot]] if kind == "length" else [])
    assert not final["capture_complete"] and not final["answer_complete"]
    directory = frozen[0] / "results" / p.SLOTS[bad_slot]
    assert (directory / "work-review.md").exists() is (kind == "critical")
    if kind in ("length", "over_cap"):
        assert final["slots"][bad_slot]["progress"]["valid"]
    bindings = read(frozen[0] / "bindings.json")
    assert all(row.items() >= bindings[row["slot"]].items() for row in final["slots"])


@pytest.mark.parametrize("count", [None, 0, 4095, 4096, 4097])
def test_length_never_salvages_parseable_content_or_fabricates_counters(
    frozen: tuple[Path, str],
    http: HTTP,
    count: int | None,
) -> None:
    terminal = event('{"groups":[]}', done=True)
    terminal["done_reason"] = "length"
    if count is None:
        del terminal["eval_count"]
    else:
        terminal["eval_count"] = count
    http.raw = line(terminal)

    def forbidden(*_args: Any) -> Any:
        pytest.fail("Length must not reach review")

    final = p._run(frozen[0], "Offline approval", frozen[1], http.exchange, http.clock, forbidden)[
        "accounting"
    ]
    assert len(http.posts) == 1 and not final["rendered"] and not final["reviewed"]
    row = final["slots"][0]
    assert row["length_cap_match"] is (None if count is None else count == 4096)
    assert ("eval_count" in row["progress"]["returned"]) is (count is not None)
    assert row["terminal_outcome"] == "censored_length"


@pytest.mark.parametrize("count", [None, 4096])
def test_stop_allows_absent_or_exact_cap_counter(
    frozen: tuple[Path, str], http: HTTP, count: int | None
) -> None:
    terminal = event('{"groups":[]}', done=True)
    if count is None:
        del terminal["eval_count"]
    else:
        terminal["eval_count"] = count
    http.raw = line(terminal)
    final = run(frozen, http)["accounting"]
    assert final["answer_complete"] and final["review_complete"] and len(http.posts) == 16
    assert all(
        ("eval_count" in row["progress"]["returned"]) is (count is not None)
        for row in final["slots"]
    )


@pytest.mark.parametrize("phase", ["before", "after"])
@pytest.mark.parametrize("key", list(p.IDENTITY))
def test_identity_and_defaults_gate_before_and_after_every_transport(
    frozen: tuple[Path, str],
    http: HTTP,
    phase: str,
    key: str,
) -> None:
    if phase == "before":
        http.identity[key] = "changed"
    else:

        def drift(endpoint: str, _directory: Path) -> None:
            if endpoint == "/api/chat":
                http.identity[key] = "changed"

        http.hook = drift
    final = run(frozen, http)["accounting"]
    assert len(http.posts) == (phase == "after")
    assert not final["capture_complete"] and not final["rendered"]


@pytest.mark.parametrize(
    "verdict",
    [
        None,
        {},
        {"critical": False, "assessment": " "},
        {"critical": 0, "assessment": "test"},
        {"critical": False, "assessment": "test", "pass": True},
    ],
)
def test_malformed_review_stops_after_saved_empty_render(
    frozen: tuple[Path, str], http: HTTP, verdict: Any
) -> None:
    final = p._run(
        frozen[0],
        "Offline approval",
        frozen[1],
        http.exchange,
        http.clock,
        lambda _s, _r, _d: verdict,
    )["accounting"]
    assert len(http.posts) == 1 and final["rendered"] == [p.SLOTS[0]] and not final["reviewed"]


def test_missing_callback_stops_before_metadata(frozen: tuple[Path, str], http: HTTP) -> None:
    missing: Any = None
    final = p._run(frozen[0], "Offline approval", frozen[1], http.exchange, http.clock, missing)[
        "accounting"
    ]
    assert not http.calls and not final["possibly_sent"]


@pytest.mark.parametrize(
    "boundary",
    [
        "final.json",
        "manifest.json",
        "outcome.json",
        "meaning-review.json",
        "progress.json",
        "observed.json",
        "result.json",
    ],
)
def test_storage_failures_preserve_independent_evidence_and_prevent_completion(
    frozen: tuple[Path, str],
    http: HTTP,
    monkeypatch: pytest.MonkeyPatch,
    boundary: str,
) -> None:
    save = p._save

    def fail(path: Path, value: object) -> None:
        if path.name == boundary:
            raise OSError("Synthetic storage failure")
        save(path, value)

    monkeypatch.setattr(p, "_save", fail)
    returned = run(frozen, http)
    assert not returned["post_seal_observation"]["completion_eligible"]
    assert not returned["accounting"]["capture_complete"]
    assert (frozen[0] / "results/running.json").exists()
    if boundary != "manifest.json":
        assert returned["accounting"] == read(frozen[0] / "results/manifest.json")["accounting"]


@pytest.mark.parametrize(
    "boundary", ["validation", "metadata", "generation", "review", "final.json", "manifest.json"]
)
def test_shared_deadline_includes_validation_transport_review_and_post_seal(
    frozen: tuple[Path, str],
    http: HTTP,
    monkeypatch: pytest.MonkeyPatch,
    boundary: str,
) -> None:
    validate, save = p._validate, p._save
    if boundary == "validation":

        def slow_validate(
            output: Path, pin: str
        ) -> tuple[dict[str, Any], tuple[p.review.Prepared, ...]]:
            result = validate(output, pin)
            http.now = 3601
            return result

        monkeypatch.setattr(p, "_validate", slow_validate)
    elif boundary in ("metadata", "generation"):

        def late(endpoint: str, _directory: Path) -> None:
            if boundary == "metadata" or endpoint == "/api/chat":
                http.now = 3601

        http.hook = late
    else:

        def slow_save(path: Path, value: object) -> None:
            save(path, value)
            if path.name == ("meaning-review.json" if boundary == "review" else boundary):
                http.now = 3601

        monkeypatch.setattr(p, "_save", slow_save)
    returned = run(frozen, http)
    assert not returned["post_seal_observation"]["completion_eligible"]
    assert returned["post_seal_observation"]["overrun_seconds"] >= 1
    if boundary == "manifest.json":
        assert returned["accounting"]["capture_complete"]
        assert returned["accounting"] == read(frozen[0] / "results/manifest.json")["accounting"]
    else:
        assert not returned["accounting"]["capture_complete"]


@pytest.mark.parametrize("failure", ["interrupt", "timeout", "exit"])
def test_transport_failure_keeps_raw_progress_and_unsent_repeat_identities(
    frozen: tuple[Path, str], http: HTTP, failure: str
) -> None:
    http.failure = failure
    http.raw = line(event(thinking="Synthetic partial")) + b'{"message":"unfinished'
    if failure == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            run(frozen, http)
        final = read(frozen[0] / "results/manifest.json")["accounting"]
    else:
        final = run(frozen, http)["accounting"]
    assert len(http.posts) == 1 and final["counts"]["attempted"] == 1
    assert final["unsent"] == list(p.SLOTS[1:])
    directory = frozen[0] / "results" / p.SLOTS[0]
    assert (directory / "response/body.raw").read_bytes() == http.raw
    assert read(directory / "observed.json")["thinking"] == "Synthetic partial"
    assert not (directory / "result.json").exists()


@pytest.mark.parametrize("name", ["work_review_schema", "_work_review_schema_http"])
def test_inherited_source_import_pin_survives_mutation_before_profile_import(
    source: Path, name: str
) -> None:
    script = """import importlib, pathlib, subprocess, sys
module = importlib.import_module("prototypes.reviewable_draft." + sys.argv[1])
path = pathlib.Path(module.__file__)
path.write_bytes(path.read_bytes() + b"\\n# Synthetic import drift\\n")
subprocess.check_output(["git", "add", "."])
subprocess.check_output(["git", "-c", "user.name=Synthetic", "-c",
    "user.email=synthetic@example.invalid", "-c", "commit.gpgsign=false",
    "commit", "-qm", "Synthetic import drift"])
from prototypes.reviewable_draft import work_review_broader as p
try:
    p._source()
except ValueError as error:
    assert "Imported source drift" in str(error)
else:
    raise AssertionError("Inherited import baseline refreshed")
"""
    subprocess.check_output(
        [sys.executable, "-B", "-c", script, name], cwd=source, stderr=subprocess.PIPE
    )


def test_callback_uses_unchanged_scoped_timer_and_refuses_existing_timer_or_thread() -> None:
    assert p._assess is p.baseline._assess and p._assessment_ready is p.baseline._assessment_ready
    with ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(RuntimeError, match="main thread"):
            pool.submit(p._assessment_ready, accepted).result()
    signal.setitimer(signal.ITIMER_REAL, 10)
    try:
        with pytest.raises(RuntimeError, match="existing"):
            p._assessment_ready(accepted)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    source = {name: (REAL_ROOT / name).read_bytes() for name in p.NAMES}
    _, packets = p._files(source, p.IDENTITY, "work-review-broader-" + "a" * 32)
    result = p.review.decode(packets[0], '{"groups":[]}')
    handler = signal.getsignal(signal.SIGALRM)

    def block(_slot: str, _result: p.review.Result, _deadline: float) -> dict[str, Any]:
        time.sleep(1)
        pytest.fail("Scoped timer must interrupt callback")

    with pytest.raises(TimeoutError):
        p._assess(p.SLOTS[0], result, time.monotonic() + 0.02, block, time.monotonic)
    assert signal.getsignal(signal.SIGALRM) == handler
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


@pytest.mark.parametrize(
    "kind", ["model", "counter", "trailing", "eof", "ndjson", "duplicate_terminal"]
)
def test_stream_integrity_failures_never_reach_review_or_next_request(
    frozen: tuple[Path, str], http: HTTP, kind: str
) -> None:
    value = event('{"groups":[]}', done=True)
    if kind == "model":
        value["model"] = "wrong"
    elif kind == "counter":
        value["eval_count"] = True
    http.raw = line(value)
    if kind == "trailing":
        http.raw += b"garbage"
    elif kind == "eof":
        http.raw = line(event('{"groups":[]}'))
    elif kind == "ndjson":
        http.raw = b"{broken}\n"
    elif kind == "duplicate_terminal":
        http.raw += line(value)

    def forbidden(*_a: Any) -> Any:
        pytest.fail("Invalid stream cannot be reviewed")

    final = p._run(frozen[0], "Offline approval", frozen[1], http.exchange, http.clock, forbidden)[
        "accounting"
    ]
    assert len(http.posts) == 1 and not final["rendered"] and not final["reviewed"]
    assert final["failed"] == [p.SLOTS[0]] and final["unsent"] == list(p.SLOTS[1:])


def test_nonempty_results_keep_separate_writing_and_distinct_repeat_result_bindings(
    frozen: tuple[Path, str],
) -> None:
    _, packets = p._validate(*frozen)
    results = [p.review.decode(packet, '{"groups":[["T1"]]}') for packet in packets]
    assert len({result.binding for result in results}) == 16
    for result in results:
        rendered = p.review.render_result(result)
        assert result.groups[0].refs == ("T1",)
        assert result.snapshot.sources[0].text.strip() in rendered
        assert result.snapshot.handwritten_text.strip() in rendered


def test_failed_transport_can_retain_valid_length_terminal_but_cannot_render(
    frozen: tuple[Path, str], http: HTTP
) -> None:
    value = event('{"groups":[]}', done=True)
    value["done_reason"] = "length"
    http.raw = line(value)
    http.failure = "exit"
    final = run(frozen, http)["accounting"]
    assert final["failed"] == final["length_censored"] == [p.SLOTS[0]]
    assert not final["rendered"] and not final["reviewed"] and len(http.posts) == 1
