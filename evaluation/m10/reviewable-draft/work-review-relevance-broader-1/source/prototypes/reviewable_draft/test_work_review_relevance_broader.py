"""Offline sixteen-slot relevance capture and required Chief gates; no model or HTTP calls."""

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

from . import work_review_relevance_broader as p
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
                == read(p.ROOT / p.REQUESTS)["fixed_schedule"][len(self.posts)]["request_sha256"]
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
    script = """import socket, sys
from pathlib import Path
socket.socket.connect = lambda *a, **k: (_ for _ in ()).throw(AssertionError("No network"))
socket.create_connection = socket.socket.connect
from prototypes.reviewable_draft import work_review_relevance_broader as p
def guard(frame, event, _arg):
    if event == "call" and frame.f_code.co_name in ("freeze", "run", "_run"):
        raise AssertionError("Closed collector invoked")
sys.setprofile(guard)
source = {name: (p.ROOT / name).read_bytes() for name in p.NAMES}
generation = "work-review-relevance-broader-" + "a" * 32
files, packets = p._files(source, p._identity(p.IDENTITY), generation)
assert len(packets) == 16
paths = {str(Path(m.__file__).resolve().relative_to(p.ROOT))
    for m in list(sys.modules.values()) if getattr(m, "__file__", None)
    and Path(m.__file__).is_file() and Path(m.__file__).resolve().is_relative_to(p.ROOT)}
assert paths <= set(p.RUNTIME) <= set(p.NAMES)
assert set(p.LOADED) == set(p.RUNTIME)
"""
    subprocess.check_output([sys.executable, "-c", script], cwd=REAL_ROOT, stderr=subprocess.PIPE)


@pytest.mark.parametrize("failure", ["exception", "timeout", "interrupt", "save", "late_save"])
@pytest.mark.parametrize("bad_slot", [0, 15])
def test_callback_and_assessment_save_failures_stop_after_saved_render(
    frozen: tuple[Path, str],
    http: HTTP,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    bad_slot: int,
) -> None:
    save = p._save

    def assess(slot: str, result: p.review.Result, deadline: float) -> dict[str, Any]:
        if slot != p.SLOTS[bad_slot]:
            return accepted(slot, result, deadline)
        if failure == "exception":
            raise OSError("Authored host failure")
        if failure == "interrupt":
            raise KeyboardInterrupt("Authored host interrupt")
        if failure == "timeout":
            http.now = deadline
        return accepted(slot, result, deadline)

    def save_review(path: Path, value: object) -> None:
        target = path.name == "meaning-review.json" and path.parent.name == p.SLOTS[bad_slot]
        if target and failure == "save":
            raise OSError("Authored review save failure")
        save(path, value)
        if target and failure == "late_save":
            http.now = 5401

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
    assert not final["capture_complete"] and len(http.posts) == bad_slot + 1
    assert final["unsent"] == list(p.SLOTS[bad_slot + 1 :])
    assert (frozen[0] / "results" / p.SLOTS[bad_slot] / "work-review.md").exists()


def test_earlier_http_import_keeps_its_independent_source_baseline(source: Path) -> None:
    script = """from pathlib import Path
import subprocess
from prototypes.reviewable_draft import _work_review_relevance_broader_http as http
path = Path(http.__file__)
original = http.LOADED_SOURCE_SHA256
path.write_bytes(path.read_bytes() + b"\\n# Authored changed helper source\\n")
subprocess.check_output(["git", "add", "."])
subprocess.check_output(["git", "-c", "user.name=Synthetic", "-c",
    "user.email=synthetic@example.invalid", "-c", "commit.gpgsign=false",
    "commit", "-qm", "Authored helper source change"])
from prototypes.reviewable_draft import work_review_relevance_broader as probe
assert probe.LOADED[probe.HERE + "_work_review_relevance_broader_http.py"] == original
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
    assert sum(endpoint != "/api/chat" for _, endpoint, _ in http.calls) == 96
    assert all(
        remaining == pytest.approx(360 if endpoint == "/api/chat" else 10, rel=0, abs=1e-9)
        for _, endpoint, remaining in http.calls
    )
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


@pytest.mark.parametrize("bad_slot", [0, 11, 12, 13, 14, 15])
@pytest.mark.parametrize("kind", ["critical", "length", "technical", "over_cap"])
def test_failures_stop_at_first_or_later_slot_without_an_extra_launch(
    frozen: tuple[Path, str],
    http: HTTP,
    bad_slot: int,
    kind: str,
) -> None:
    terminal = event('{"groups":[]}', done=True)
    if kind == "length":
        terminal["done_reason"] = "length"
    if kind == "over_cap":
        terminal["eval_count"] = 8193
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


@pytest.mark.parametrize("count", [None, 4096, 8192, 8193])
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
    assert row["length_cap_match"] is (None if count is None else count == 8192)
    assert ("eval_count" in row["progress"]["returned"]) is (count is not None)
    assert row["terminal_outcome"] == "censored_length"


@pytest.mark.parametrize("count", [None, 8192])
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


def test_missing_callback_stops_before_metadata(frozen: tuple[Path, str], http: HTTP) -> None:
    missing: Any = None
    final = p._run(frozen[0], "Offline approval", frozen[1], http.exchange, http.clock, missing)[
        "accounting"
    ]
    assert not http.calls and not final["possibly_sent"]


@pytest.mark.parametrize(
    "boundary",
    [
        "running.json",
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
    assert (frozen[0] / "results/running.json").exists() is (boundary != "running.json")
    if boundary == "running.json":
        assert not http.calls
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
            http.now = 5401
            return result

        monkeypatch.setattr(p, "_validate", slow_validate)
    elif boundary in ("metadata", "generation"):

        def late(endpoint: str, _directory: Path) -> None:
            if boundary == "metadata" or endpoint == "/api/chat":
                http.now = 5401

        http.hook = late
    else:

        def slow_save(path: Path, value: object) -> None:
            save(path, value)
            if path.name == ("meaning-review.json" if boundary == "review" else boundary):
                http.now = 5401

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
def test_transport_failure_keeps_raw_progress_and_unsent_slot_identities(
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


@pytest.mark.parametrize(
    "name",
    [
        "work_review_completion",
        "_work_review_completion_http",
        "_work_review_broader_http",
        "work_review_relevance",
        "_work_review_relevance_http",
    ],
)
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
from prototypes.reviewable_draft import work_review_relevance_broader as p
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
    assert p._assess is not p.broader._assess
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
    _, packets = p._files(source, p.IDENTITY, "work-review-relevance-broader-" + "a" * 32)
    result = p.review.decode(packets[0], '{"groups":[]}')
    handler = signal.getsignal(signal.SIGALRM)

    def block(_slot: str, _result: p.review.Result, _deadline: float) -> dict[str, Any]:
        time.sleep(1)
        pytest.fail("Scoped timer must interrupt callback")

    with pytest.raises(TimeoutError):
        p._assess(p.SLOTS[0], result, time.monotonic() + 0.02, block, time.monotonic)
    assert signal.getsignal(signal.SIGALRM) == handler
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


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


def test_all_thirteen_wires_sixteen_bindings_and_complete_source_closure(
    frozen: tuple[Path, str],
) -> None:
    output, pin = frozen
    manifest, packets = p._validate(output, pin)
    declared = read(REAL_ROOT / p.REQUESTS)
    original = read(REAL_ROOT / (p.PRIOR_REQUESTS))["cases"]
    inputs = read(REAL_ROOT / (p.PROPOSAL + "inputs.json"))["cases"]
    settings = manifest["settings"]
    assert (settings["requests"], settings["unique_cases"], settings["seconds"]) == (16, 13, 5400)
    assert (settings["per_generation_seconds"], settings["per_metadata_seconds"]) == (360, 10)
    assert settings["retries"] == settings["prefreeze_live_calls"] == 0
    assert settings["metadata_exchanges_maximum"] == 96
    assert settings["num_predict"] == 8192 and settings["planned_additional_observations"] == list(
        p.SLOT_CASES[13:]
    )
    assert json.loads((output / "schedule.json").read_bytes()) == declared["fixed_schedule"]
    assert (
        len(packets)
        == len({v.binding for v in packets})
        == len({v.generation_id for v in packets})
        == 16
    )
    assert len({v.snapshot.snapshot_id for v in packets}) == 13
    assert set(p.NAMES) >= {*p.relevance.NAMES, *p.RUNTIME, *p.ACCEPTED}
    assert p.LOADED.items() >= p.relevance.LOADED.items()
    assert all(
        p._hash((REAL_ROOT / n).read_bytes()) == p.ACCEPTED[n]
        for n in (
            p.HERE + "work_review_broader_8192.py",
            p.HERE + "_work_review_broader_8192_http.py",
            p.HERE + "test_work_review_broader_8192.py",
            p.HERE + "test_work_review_broader_8192_http.py",
            p.HERE + "WORK_REVIEW_BROADER_8192.md",
            p.HERE + "work_review_relevance.py",
            p.HERE + "_work_review_relevance_http.py",
            p.HERE + "test_work_review_relevance.py",
            p.HERE + "test_work_review_relevance_http.py",
            p.HERE + "WORK_REVIEW_RELEVANCE.md",
            p.CRITERIA,
            p.AUTHORIZATION,
            p.REQUESTS,
            p.REFERENCE,
            p.PROMPT,
        )
    )
    assert p._inventory(output) == {**manifest["files"], "manifest.json": pin}
    bindings = read(output / "bindings.json")
    for index, (row, packet) in enumerate(zip(declared["fixed_schedule"], packets, strict=True)):
        case, slot = row["case"], row["slot"]
        assert row["observation"] == (1 + (index >= 13))
        assert row["planned_repeat"] is (index >= 13)
        assert packet.generation_id == manifest["generation_id"] + "/" + slot
        assert bindings[slot].items() >= row.items()
        assert read(output / f"snapshots/{slot}.json")[case] == inputs[case]["snapshot"]
        assert packet.snapshot.handwritten_text == inputs[case]["snapshot"]["handwritten_text"]
        wire = p._read(output, f"requests/{slot}.json")
        assert wire == p._bytes(declared["cases"][case]["payload"])
        assert p._hash(wire) == row["request_sha256"]
        prior = p._load(p._bytes(original[case]["payload"]))
        assert prior["options"]["num_predict"] == 8192
        appendix = (
            p.PROMPT_PREFIX
            + json.dumps(prior["format"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            + "\n"
        )
        assert prior["messages"][0]["content"] == p.review.PROMPT + appendix
        prior["messages"][0]["content"] = (REAL_ROOT / p.PROMPT).read_text() + appendix
        assert p._bytes(prior) == wire
        assert packet.payload()["messages"][0]["content"] == p.review.PROMPT
        assert bindings[slot]["actual_wire_sha256"] == p._hash(wire)
        assert bindings[slot]["model_neutral_payload_sha256"] == p._hash(
            packet.payload_json.encode()
        )
        body = p._load(wire)
        assert set(body["options"]) == {"temperature", "num_ctx", "num_predict"}
        user = p._load(body["messages"][1]["content"].encode())
        assert set(user) == {"meeting", "speech"}
        assert all(row["id"].startswith("T") for row in user["speech"])
        result = p.review.decode(packet, '{"groups":[["T1"]]}')
        rendered = p.review.render_result(result)
        assert packet.snapshot.sources[0].text.strip() in rendered
        assert packet.snapshot.handwritten_text.strip() in rendered


@pytest.mark.parametrize(
    "target",
    [
        "criteria",
        "authorization",
        "requests",
        "identity",
        "prompt",
        "hidden_declaration",
        "old_helper",
        "new_helper",
        "unsent",
        "binding",
        "hidden_proposal",
        "hidden_freeze",
        "symlink",
    ],
)
def test_any_source_or_freeze_drift_blocks_all_exchanges(
    source: Path, frozen: tuple[Path, str], http: HTTP, target: str
) -> None:
    output = frozen[0]
    paths = dict(
        criteria=source / p.CRITERIA,
        authorization=source / p.AUTHORIZATION,
        requests=source / p.REQUESTS,
        identity=source / p.REFERENCE,
        prompt=source / p.PROMPT,
        hidden_declaration=source / (p.ANALYSIS + ".hidden"),
        old_helper=source / (p.HERE + "_work_review_completion_http.py"),
        new_helper=source / p.RUNTIME[-1],
        unsent=output / f"requests/{p.SLOTS[15]}.json",
        binding=output / "bindings.json",
        hidden_proposal=source / (p.PROPOSAL + ".hidden"),
        hidden_freeze=output / ".hidden",
        symlink=output / f"snapshots/{p.SLOTS[15]}.json",
    )
    path = paths[target]
    if target == "symlink":
        data = path.read_bytes()
        path.unlink()
        other = output.parent / "synthetic-snapshot"
        other.write_bytes(data)
        path.symlink_to(other)
    else:
        path.write_bytes(b"Synthetic drift")
    final = run(frozen, http)["accounting"]
    assert not http.calls and not final["possibly_sent"]
    assert not final["capture_complete"] and final["unsent"] == list(p.SLOTS)


@pytest.mark.parametrize(
    "name",
    [
        p.CRITERIA,
        p.AUTHORIZATION,
        p.REQUESTS,
        p.REFERENCE,
        p.PROMPT,
        p.relevance.CRITERIA,
        p.relevance.AUTHORIZATION,
        p.relevance.REQUESTS,
        p.relevance.REFERENCE,
        p.relevance.PROMPT,
        p.HERE + "work_review_relevance.py",
        p.HERE + "_work_review_relevance_http.py",
        p.HERE + "test_work_review_relevance.py",
        p.HERE + "test_work_review_relevance_http.py",
        p.HERE + "WORK_REVIEW_RELEVANCE.md",
        p.HERE + "WORK_REVIEW_COMPLETION.md",
        "evaluation/m10/reviewable-draft/work-review-completion-1-analysis/next-proposal.json",
    ],
)
def test_committed_accepted_source_mutation_is_rejected(source: Path, name: str) -> None:
    path = source / name
    path.write_bytes(path.read_bytes() + b"\n")
    git(source, "add", ".")
    git(
        source,
        "-c",
        "user.name=Synthetic",
        "-c",
        "user.email=synthetic@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "Synthetic pin drift",
    )
    with pytest.raises(
        ValueError, match="Imported source drift|Accepted work-review source changed"
    ):
        p._source()


@pytest.mark.parametrize(
    "field",
    [
        "title",
        "started_at",
        "attendees",
        "my_name",
        "transcript",
        "handwritten_text",
        "sources",
        "snapshot_id",
    ],
)
def test_complete_snapshot_validation_rejects_every_field(field: str) -> None:
    source = {name: (REAL_ROOT / name).read_bytes() for name in p.NAMES}
    name = p.PROPOSAL + "inputs.json"
    data = p._load(source[name])
    # The handwritten source remains part of the complete snapshot, never the request.
    snapshot = data["cases"]["fresh_independent_tasks"]["snapshot"]
    if field == "sources":
        snapshot[field][-1]["text"] += "Synthetic drift"
    elif field == "attendees":
        snapshot[field].append("Synthetic drift")
    else:
        snapshot[field] += "Synthetic drift"
    source[name] = p._bytes(data)
    with pytest.raises(ValueError, match="Complete snapshot"):
        p._snapshots(source)


def test_remaining_time_caps_metadata_and_generation_inside_shared_deadline(
    frozen: tuple[Path, str], http: HTTP, monkeypatch: pytest.MonkeyPatch
) -> None:
    http.now = 5380
    origin = http.now
    validate = p._validate
    spent = False

    def spend(output: Path, pin: str) -> tuple[dict[str, Any], tuple[p.review.Prepared, ...]]:
        nonlocal spent
        result = validate(output, pin)
        if not spent:
            http.now = origin + 5385
            spent = True
        return result

    monkeypatch.setattr(p, "_validate", spend)
    final = run(frozen, http)["accounting"]
    assert final["capture_complete"] and len(http.posts) == 16
    assert all(
        0 < remaining <= 10
        for _method, endpoint, remaining in http.calls
        if endpoint != "/api/chat"
    )
    assert all(
        0 < remaining < 15 for _method, endpoint, remaining in http.calls if endpoint == "/api/chat"
    )


@pytest.mark.parametrize("target", ["request", "snapshot", "binding", "settings"])
def test_rehashed_freeze_drift_cannot_replace_reconstructed_artifacts(
    frozen: tuple[Path, str], http: HTTP, target: str
) -> None:
    output, _ = frozen
    manifest = read(output / "manifest.json")
    slot = p.SLOTS[4]
    name = {
        "request": f"requests/{slot}.json",
        "snapshot": f"snapshots/{slot}.json",
        "binding": "bindings.json",
        "settings": "settings.json",
    }[target]
    value = read(output / name)
    if target == "request":
        value["options"]["num_predict"] = 4096
    elif target == "snapshot":
        value[p.SLOT_CASES[4]]["handwritten_text"] += "Synthetic drift"
    elif target == "binding":
        value[slot]["generation_id"] = value[p.SLOTS[0]]["generation_id"]
    else:
        value["seconds"] += 1
    changed = p._bytes(value)
    (output / name).write_bytes(changed)
    manifest["files"][name] = p._hash(changed)
    data = p._bytes(manifest)
    (output / "manifest.json").write_bytes(data)
    final = run((output, p._hash(data)), http)["accounting"]
    assert not http.calls and final["unsent"] == list(p.SLOTS)


@pytest.mark.parametrize("boundary", ["request.json", "work-review.md", "attempt.json"])
def test_write_failure_stops_before_later_slots(
    frozen: tuple[Path, str], http: HTTP, monkeypatch: pytest.MonkeyPatch, boundary: str
) -> None:
    write = p._write

    def fail(path: Path, data: bytes) -> None:
        if path.name == boundary:
            raise OSError("Synthetic exclusive write failure")
        write(path, data)

    monkeypatch.setattr(p, "_write", fail)
    final = run(frozen, http)["accounting"]
    assert len(http.posts) == (1 if boundary == "work-review.md" else 0)
    assert not final["capture_complete"] and not final["reviewed"]
    assert not final["rendered"]
    assert final["counts"]["attempted"] == (boundary != "request.json")


@pytest.mark.parametrize("width", [1, 7])
def test_reused_8192_replay_keeps_utf8_and_unlogged_tail_rules(tmp_path: Path, width: int) -> None:
    terminal = event('{"groups":[]}', thinking="Synthetic é思考", done=True)
    terminal.update(done_reason="length", eval_count=8192)
    raw = line(terminal)
    (tmp_path / "body.raw").write_bytes(raw)
    chunks = [
        dict(offset=i, length=len(raw[i : i + width]), seconds=i / 100)
        for i in range(0, len(raw), width)
    ]
    (tmp_path / "chunks.jsonl").write_bytes(b"".join(line(row) for row in chunks))
    stream = p._stream(tmp_path)
    assert type(stream) is p.completion.Stream and stream.progress()["valid"]
    assert stream.progress()["length_cap_match"] is True
    assert stream.thinking == "Synthetic é思考"
    (tmp_path / "chunks.jsonl").write_bytes(b"{partial")
    stream = p._stream(tmp_path)
    assert not stream.progress()["valid"] and stream.first_content is None
    assert "Unlogged raw tail" in str(stream.error)


@pytest.mark.parametrize(
    "verdict",
    [
        {},
        {"critical": False},
        {"critical": 0, "assessment": "Synthetic review"},
        {"critical": False, "assessment": "  "},
        {"critical": False, "assessment": 1},
        {"critical": False, "assessment": "Synthetic review", "pass": True},
    ],
)
def test_bad_chief_verdict_stops_with_render_preserved(
    frozen: tuple[Path, str], http: HTTP, verdict: dict[str, Any]
) -> None:
    def assess(_slot: str, _result: p.review.Result, _deadline: float) -> dict[str, Any]:
        return verdict

    final = p._run(frozen[0], "Synthetic approval", frozen[1], http.exchange, http.clock, assess)[
        "accounting"
    ]
    assert len(http.posts) == 1 and final["rendered"] == [p.SLOTS[0]]
    assert not final["reviewed"] and not final["answer_complete"]
    assert final["unsent"] == list(p.SLOTS[1:])
    assert not (frozen[0] / "results" / p.SLOTS[0] / "meaning-review.json").exists()


def test_visible_analysis_siblings_are_allowed_outside_the_declaration_pins(
    source: Path, frozen: tuple[Path, str]
) -> None:
    for name in (
        "launch-script.txt",
        "verdict-script.txt",
        "launch-declaration.json",
        "engineering.json",
        "audit.json",
        "outcome.json",
        "report.md",
        "seal.json",
    ):
        (source / p.ANALYSIS / name).write_text("Synthetic later evidence\n")
    manifest, _ = p._validate(*frozen)
    assert all("launch-script.txt" not in name for name in manifest["files"])
    assert {name for name in p.NAMES if name.startswith(p.ANALYSIS)} == {
        p.AUTHORIZATION,
        p.CRITERIA,
        p.REQUESTS,
        p.REFERENCE,
        p.PROMPT,
    }


@pytest.mark.parametrize("kind", ["hidden", "symlink"])
def test_unsafe_analysis_siblings_fail_closed(
    source: Path, frozen: tuple[Path, str], kind: str
) -> None:
    folder = source / p.ANALYSIS / "later"
    folder.mkdir()
    target = folder / (".hidden" if kind == "hidden" else "linked")
    if kind == "hidden":
        target.write_text("Synthetic hidden evidence")
    else:
        target.symlink_to(source / p.PROMPT)
    with pytest.raises(ValueError):
        p._validate(*frozen)


@pytest.mark.parametrize("case", p.CASES)
def test_every_original_complete_snapshot_is_validated(case: str) -> None:
    source = {name: (REAL_ROOT / name).read_bytes() for name in p.NAMES}
    snapshots = p._snapshots(source)
    assert set(snapshots) == set(p.broader.CASES) and len(snapshots) == 13
    name = p.PROPOSAL + "inputs.json"
    inputs = p._load(source[name])
    inputs["cases"][case]["snapshot"]["title"] += "Synthetic drift"
    source[name] = p._bytes(inputs)
    with pytest.raises(ValueError, match="Complete snapshot"):
        p._snapshots(source)


def test_repeats_preserve_whole_speech_and_writing_without_quality_claims(
    frozen: tuple[Path, str],
) -> None:
    output, pin = frozen
    _, packets = p._validate(output, pin)
    prior_criteria = read(REAL_ROOT / p.inherited.CRITERIA)["cases"]
    assert read(REAL_ROOT / p.CRITERIA)["cases"] == {case: prior_criteria[case] for case in p.CASES}
    provenance = read(output / "input-provenance.json")
    assert provenance["familiar_cases"] == 13 and provenance["observations"] == 16
    assert not any(
        provenance[key]
        for key in (
            "held_out",
            "authored_selections_sent",
            "historical_regrading",
            "causal_improvement_claim",
            "reliability_claim",
        )
    )
    assert len({packet.binding for packet in packets}) == 16
    for case in p.CASES:
        indices = [index for index, scheduled in enumerate(p.SLOT_CASES) if scheduled == case]
        assert len(indices) == (2 if case in p.SLOT_CASES[13:] else 1)
        repeated = [packets[index] for index in indices]
        assert all(packet.snapshot == repeated[0].snapshot for packet in repeated)
        wires = [p._read(output, f"requests/{p.SLOTS[index]}.json") for index in indices]
        assert all(wire == wires[0] for wire in wires)
        user = p._load(p._load(wires[0])["messages"][1]["content"].encode())
        snapshot = repeated[0].snapshot
        assert user["speech"] == [
            dict(id=item.id, speaker=item.speaker, timestamp=item.timestamp, text=item.text)
            for item in snapshot.sources
            if item.kind == "transcript"
        ]
        assert p._load(wires[0])["format"] == repeated[0].payload()["format"]
        result = p.review.decode(repeated[0], '{"groups":[]}')
        assert result.snapshot.handwritten_text == snapshot.handwritten_text
        if snapshot.handwritten_text:
            assert snapshot.handwritten_text.strip() in p.review.render_result(result)
            assert snapshot.handwritten_text not in p._load(wires[0])["messages"][1]["content"]


def test_exact_original_order_three_named_repeats_and_four_overlap_wires(
    frozen: tuple[Path, str],
) -> None:
    output, _ = frozen
    repeats = ("fresh_partial_withdrawal", "fresh_fact_and_request", "fresh_long_context")
    assert p.SLOT_CASES == (*p.inherited.CASES, *repeats)
    assert p.CASES == p.inherited.CASES and len(p.CASES) == 13
    focused = read(REAL_ROOT / p.relevance.REQUESTS)["cases"]
    assert (REAL_ROOT / p.PROMPT).read_bytes() == (REAL_ROOT / p.relevance.PROMPT).read_bytes()
    wires = {
        case: p._read(output, f"requests/{p.SLOTS[index]}.json")
        for index, case in enumerate(p.CASES)
    }
    assert len(set(wires.values())) == 13
    assert len(focused) == 4
    for case, declared in focused.items():
        assert wires[case] == p._bytes(declared["payload"])
        assert p._hash(wires[case]) == declared["request_sha256"]
    with pytest.raises(FileExistsError):
        p.freeze(output, dict(p.IDENTITY))


@pytest.mark.parametrize("reason", ["stop", "length"])
@pytest.mark.parametrize("field", p.runtime.COUNTS)
@pytest.mark.parametrize("value", [True, -1, 1.5, "8192", None])
def test_every_malformed_counter_is_a_technical_stop(reason: str, field: str, value: Any) -> None:
    terminal = event('{"groups":[]}', done=True)
    terminal.update(done_reason=reason)
    terminal[field] = value
    stream = p.Stream()
    stream.feed(line(terminal), 0.01)
    assert not stream.progress()["valid"]
    assert stream.error and "Malformed returned count/duration" in stream.error


@pytest.mark.parametrize("reply", ['{"groups":[["T999"]]}', '{"groups":[["N1"]]}', "{broken"])
def test_invalid_answer_cannot_render_or_reach_meaning_review(
    frozen: tuple[Path, str],
    http: HTTP,
    reply: str,
) -> None:
    http.raw = line(event(reply, done=True))
    final = run(frozen, http)["accounting"]
    assert len(http.posts) == 1 and final["failed"] == [p.SLOTS[0]]
    assert not final["rendered"] and not final["reviewed"]
    assert final["unsent"] == list(p.SLOTS[1:])


@pytest.mark.parametrize(
    "generation",
    [
        "work-review-relevance-" + "a" * 32,
        "work-review-relevance-broader-" + "A" * 32,
        "work-review-relevance-broader-" + "a" * 31,
        "work-review-relevance-broader-" + "a" * 32 + "/../escape",
    ],
)
def test_only_new_generation_namespace_is_accepted(generation: str) -> None:
    with pytest.raises(ValueError, match="generation identity"):
        p._files({}, p.IDENTITY, generation)


def test_candidate_source_must_be_an_ancestor_with_all_committed_files(source: Path) -> None:
    head = git(source, "rev-parse", "HEAD").decode().strip()
    # A parentless commit with identical tree cannot impersonate a reviewed ancestor.
    tree = git(source, "rev-parse", "HEAD^{tree}").decode().strip()
    unrelated = (
        git(
            source,
            "-c",
            "user.name=Synthetic",
            "-c",
            "user.email=synthetic@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit-tree",
            tree,
            "-m",
            "Synthetic unrelated source",
        )
        .decode()
        .strip()
    )
    with pytest.raises(subprocess.CalledProcessError):
        p._source(unrelated)
    assert p._source(head)[0] == head
    with pytest.raises(ValueError, match="exact reviewed"):
        p._source("HEAD")


@pytest.mark.parametrize("kind", ["parent", "symlink"])
def test_output_path_cannot_traverse_parents_or_symlinks(tmp_path: Path, kind: str) -> None:
    if kind == "parent":
        output = tmp_path / ".." / "synthetic-freeze"
    else:
        link = tmp_path / "linked"
        link.symlink_to(tmp_path, target_is_directory=True)
        output = link / "synthetic-freeze"
    with pytest.raises(ValueError, match="traverse"):
        p.freeze(output, dict(p.IDENTITY))


@pytest.mark.parametrize("failure", [KeyboardInterrupt, SystemExit])
def test_storage_interrupt_is_preserved_after_best_effort_seal(
    frozen: tuple[Path, str],
    http: HTTP,
    monkeypatch: pytest.MonkeyPatch,
    failure: type[BaseException],
) -> None:
    save = p._save

    def interrupted(path: Path, value: object) -> None:
        if path.name == "progress.json":
            raise failure("Synthetic storage interrupt")
        save(path, value)

    monkeypatch.setattr(p, "_save", interrupted)
    with pytest.raises(failure, match="Synthetic storage interrupt"):
        run(frozen, http)
    final = read(frozen[0] / "results/manifest.json")["accounting"]
    assert len(http.posts) == 1 and not final["capture_complete"]
    assert final["artifact_errors"] and final["unsent"] == list(p.SLOTS[1:])
    assert (frozen[0] / "results" / p.SLOTS[0] / "response/body.raw").read_bytes() == http.raw
