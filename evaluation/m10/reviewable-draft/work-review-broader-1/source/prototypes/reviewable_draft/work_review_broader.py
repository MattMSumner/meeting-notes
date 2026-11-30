"""Broader fixed-schedule passage-selection freeze and single-use, host-assessed capture."""

# pyright: reportPrivateUsage=false

import json
import re
import subprocess
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import _work_review_broader_http as http
from . import action_diagnostic as d
from . import runtime_probe as runtime
from . import work_review as review
from . import work_review_probe as previous
from . import work_review_schema as baseline
from . import work_review_temperature as capped
from .model import Snapshot

ROOT = Path(__file__).resolve().parents[2]
HERE = runtime.HERE
SLOT_CASES = (
    "fresh_partial_withdrawal",
    "partial_coordination_retracted",
    "fresh_fact_and_request",
    "accepted_status_answer",
    "fresh_qualified_timing",
    "qualified_external_timing",
    "fresh_independent_tasks",
    "additional",
    "fresh_full_withdrawal",
    "cancellation_with_new_task",
    "unit_equivalence",
    "fresh_long_context",
    "authored_longer_context",
    "fresh_partial_withdrawal",
    "fresh_fact_and_request",
    "fresh_long_context",
)
CASES = SLOT_CASES[:13]
SLOTS = tuple(f"{index:02}-{case}" for index, case in enumerate(SLOT_CASES, 1))
SLOT_PINS = tuple(http.CHAT_PINS[CASES.index(case)] for case in SLOT_CASES)
PROMPT_PREFIX = baseline.PROMPT_PREFIX
PROPOSAL = "evaluation/m10/reviewable-draft/work-review-broader-proposal/"
CRITERIA = "evaluation/m10/reviewable-draft/work-review-broader-1-analysis/criteria.json"
AUTHORIZATION = "evaluation/m10/reviewable-draft/work-review-broader-1-analysis/authorization.json"
PREPARATION = (
    "evaluation/m10/reviewable-draft/work-review-broader-1-analysis/identity-preparation.json"
)
NUM_PREDICT = 4096
DECLARATION = HERE + "WORK_REVIEW_BROADER.md"
ACCEPTED = {
    **baseline.ACCEPTED,
    **{
        "prototypes/__init__.py": (
            "fd0e01840c8a446201f6f56472cf8651026befbbbb6f9a460cd39d8dd9a6e718"
        ),
        "prototypes/reviewable_draft/__init__.py": (
            "612bbd8c3fc33dc6bd0bbc43b2e601e6bd08cea8150da117fe4c165cbdb5f417"
        ),
        "prototypes/reviewable_draft/model.py": (
            "28b6d23355e0f6a7a9a1391bb4502ea4fcf0417a87f721fe871ebff0ddf5ea16"
        ),
        "prototypes/reviewable_draft/generation.py": (
            "69b1d51bafce8754f1b130dbf59e6904af5ccab9bf57ee2c7e03c81d75e94c24"
        ),
        "prototypes/reviewable_draft/render.py": (
            "cbe3218448fd555a56a27e5c297cafd088bfe9f335d995d4f2c44ad833cea370"
        ),
        "prototypes/reviewable_draft/work_review.py": (
            "2f942043ae90a892141d81b7d705666d4e15e2907ed09d6ec4c2c4f59c493a68"
        ),
        "prototypes/reviewable_draft/work_review_examples.py": (
            "3ba19e633ff4d9bfcf20440a4d8a5e02ee4cc026e6ebf397be8b66c516883715"
        ),
        "prototypes/reviewable_draft/work_review_schema.py": (
            "a3c3ff2172484aa521cba3f030ecd18bd20cb2500be101676b284edd20c63184"
        ),
        "prototypes/reviewable_draft/_work_review_schema_http.py": (
            "efde9d07dd3fce318f04db5381a4e14701abcdf13e3895d228696990a931a7c1"
        ),
        "prototypes/reviewable_draft/WORK_REVIEW_SCHEMA.md": (
            "c148af49ab29d66cb80f355e944949ef8a77d4f8144b5a8148d4558c8f4cdad9"
        ),
        "prototypes/reviewable_draft/work-review-proposal/examples.json": (
            "41da04cdb6b63a07fb3c0d2d68d4cccf7a0f35ccaae01f229719ed5ad4a196e4"
        ),
        "prototypes/reviewable_draft/work-review-proposal/authored-longer-input.json": (
            "f84fa2480b11b493ad18639f0f18e1565f47e6e0d2f6d03934a1bf6530d7da1e"
        ),
        "evaluation/m10/v11/pairs.json": (
            "d2c1fc42a6d6e59ad4fd766e226862d1f137e5cd1002b6984a94abcf2bc9d35f"
        ),
        "evaluation/m10/reviewable-draft/work-review-schema-1/identity.json": (
            "7220aa7fc7cf63587441814f2756be8af0aa1c7339dcc8f9f468b31fb9b7f686"
        ),
        "evaluation/m10/reviewable-draft/work-review-schema-1-analysis/criteria.json": (
            "b70b169239a9673526795a3b480913d2dbe53b4e63aed07536d457b9eebeca5e"
        ),
        "evaluation/m10/reviewable-draft/work-review-broader-1-analysis/criteria.json": (
            "7f4f928d9b526f9e5da95b8b4f64060062973ef3b002097021fb12a32d5ae341"
        ),
        "evaluation/m10/reviewable-draft/work-review-broader-1-analysis/authorization.json": (
            "4843a4540845596c040c97636465f1149158b61e0d09d9054f8f95104cf7a2cc"
        ),
        PREPARATION: ("e10412b0e8e202772efbdf38c48e5677bf0c45d317635a8a0a82006e6ca94111"),
        "evaluation/m10/reviewable-draft/work-review-broader-proposal/README.md": (
            "118e8fb4d6d0db27934f5a9e3d81d9625f5e7c7f574e85d37d426550b3e7bde0"
        ),
        "evaluation/m10/reviewable-draft/work-review-broader-proposal/authorship.md": (
            "1f3d585d728d07fb701fda862a0fdcc7e9989cef0a108ce35ab0bf1b12f59ff6"
        ),
        "evaluation/m10/reviewable-draft/work-review-broader-proposal/criteria.json": (
            "4c2c6d8c3254f9dcef9ae1d850b51f0ddb3eba7fb321a7b5dd0bf90c52bce3b3"
        ),
        "evaluation/m10/reviewable-draft/work-review-broader-proposal/fresh-cases.json": (
            "eebc3642caba839a3eb9aa9087f0ab956e4db7bdf734436f6cdce556f82ff3ed"
        ),
        "evaluation/m10/reviewable-draft/work-review-broader-proposal/inputs.json": (
            "d9c3099f47862f84fd1ca45a6ce07f6b5c15ba742c891963555c47313afcfef4"
        ),
        "evaluation/m10/reviewable-draft/work-review-broader-proposal/requests.json": (
            "bcd2f842ad6991b0f6cbfd9aa254787a2805b54b5b5e537475c3a4e0c4c3a266"
        ),
        "evaluation/m10/reviewable-draft/work-review-broader-proposal/schedule.json": (
            "9144cb2c62e2cbc044574687f452de6e7a6b10f57094af92ab9570e670ebf479"
        ),
        "evaluation/m10/reviewable-draft/work-review-broader-proposal/sources.md": (
            "3515d3359508d2017786d3ac2f05967027d7a6fad50b9fcc569e408c0ba516e4"
        ),
        "evaluation/m10/reviewable-draft/work-review-broader-proposal/manifest.json": (
            "fd8c2fa46fcbf4fca95749d92e7505fbe181bb527a5d7fcc90109c85233e01d5"
        ),
    },
}
RUNTIME = (
    *baseline.RUNTIME,
    HERE + "work_review_broader.py",
    HERE + "_work_review_broader_http.py",
)
NAMES = tuple(
    dict.fromkeys(
        (
            *baseline.NAMES,
            *ACCEPTED,
            *RUNTIME,
            DECLARATION,
            HERE + "test_work_review_broader.py",
            HERE + "test_work_review_broader_http.py",
        )
    )
)
# Keep the entire accepted import closure and the helper's earlier independent import pin.
LOADED = {
    **baseline.LOADED,
    HERE + "work_review_broader.py": d._hash(Path(__file__).read_bytes()),
    HERE + "_work_review_broader_http.py": http.LOADED_SOURCE_SHA256,
}
LIMIT, GENERATION_LIMIT, METADATA_LIMIT = 3600, 180, 10
IDENTITY = runtime.IDENTITY
_bytes, _hash, _load = d._bytes, d._hash, runtime._load
_safe, _read, _write = runtime._safe, runtime._read, runtime._write
_inventory, _identity = runtime._inventory, runtime._identity
Exchange = runtime.Exchange


def _save(path: Path, value: object) -> None:
    _write(path, _bytes(value))


def _git(*args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(ROOT), *args], stderr=subprocess.PIPE)


def _source(candidate: str | None = None) -> tuple[str, dict[str, bytes]]:
    head = _git("rev-parse", "HEAD").decode().strip()
    commit = head if candidate is None else candidate
    if type(commit) is not str or not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Expected an exact reviewed source commit")
    _git("merge-base", "--is-ancestor", commit, head)
    if _git("status", "--porcelain=v1", "--untracked-files=all", "--", *NAMES):
        raise ValueError("Dirty source/input/proposal/declaration")
    proposal_files = {
        name.removeprefix(PROPOSAL): pin
        for name, pin in ACCEPTED.items()
        if name.startswith(PROPOSAL)
    }
    if _inventory(ROOT / PROPOSAL) != proposal_files:
        raise ValueError("Proposal inventory drift, including hidden files")
    source = {name: _read(ROOT, name) for name in NAMES}
    # One Git process avoids repeatedly paying process startup during every gate.
    blobs = subprocess.check_output(
        ["git", "-C", str(ROOT), "cat-file", "--batch"],
        input="".join(f"{commit}:{name}\n" for name in NAMES).encode(),
        stderr=subprocess.PIPE,
    )
    for name, data in source.items():
        header, blobs = blobs.split(b"\n", 1)
        fields = header.split()
        if len(fields) != 3 or fields[1] != b"blob":
            raise ValueError(f"Missing committed source blob: {name}")
        size = int(fields[2])
        committed, blobs = blobs[:size], blobs[size + 1 :]
        if data != committed:
            raise ValueError(f"Committed source drift: {name}")
        if name in LOADED and _hash(data) != LOADED[name]:
            raise ValueError(f"Imported source drift: {name}; use a fresh interpreter")
    for name, pin in ACCEPTED.items():
        if _hash(source[name]) != pin:
            raise ValueError(f"Accepted work-review source changed: {name}")
    for name in d.RUNTIME:
        if source[name] != source[runtime.OLD + "source/" + name]:
            raise ValueError("Original decoder/runtime differs from committed historical freeze")
    return commit, source


def _settings() -> dict[str, Any]:
    return dict(
        contract="work-review-broader-1",
        cases=list(CASES),
        requests=16,
        unique_cases=13,
        planned_additional_observations=list(SLOT_CASES[13:]),
        schedule=list(SLOTS),
        model=http.MODEL,
        think=True,
        stream=True,
        temperature=1,
        num_ctx=32768,
        num_predict=NUM_PREDICT,
        prompt_append_prefix=PROMPT_PREFIX,
        length_terminal_stops_as_incomplete=True,
        seconds=LIMIT,
        per_generation_seconds=GENERATION_LIMIT,
        per_metadata_seconds=METADATA_LIMIT,
        retries=0,
        server_compute_cancellation_guaranteed=False,
    )


def _proposal(source: dict[str, bytes]) -> list[dict[str, Any]]:
    for name, pin in ACCEPTED.items():
        if _hash(source[name]) != pin:
            raise ValueError(f"Accepted proposal/source/authorization drift: {name}")
    manifest = _load(source[PROPOSAL + "manifest.json"])
    expected = {PROPOSAL + name: pin for name, pin in manifest["files"].items()}
    if len(expected) != 8 or any(_hash(source[n]) != pin for n, pin in expected.items()):
        raise ValueError("Expected eight unchanged manifest artifacts")
    for name, pin in manifest["source_and_input_sha256"].items():
        if _hash(source[name]) != pin:
            raise ValueError("Proposal source/input pin drift")
    schedule = _load(source[PROPOSAL + "schedule.json"])["slots"]
    criteria = _load(source[CRITERIA])
    authorization = _load(source[AUTHORIZATION])
    if (
        _bytes(schedule) != _bytes(criteria["schedule"])
        or _bytes(schedule) != _bytes(authorization["fixed_schedule"])
        or tuple(row["slot"] for row in schedule) != SLOTS
        or tuple(row["case"] for row in schedule) != SLOT_CASES
        or tuple(row["request_sha256"] for row in schedule) != SLOT_PINS
        or authorization["approved"] is not True
        or _bytes(criteria["request_budget"]) != _bytes(authorization["budget"])
    ):
        raise ValueError("Fixed authorized schedule/budget drift")
    declared = authorization["proposal_files_sha256"]
    if set(declared) != {*manifest["files"], "manifest.json"} or any(
        _hash(source[PROPOSAL + n]) != pin for n, pin in declared.items()
    ):
        raise ValueError("Expected exact nine-file proposal inventory/pins")
    if _bytes(_load(source[PREPARATION])["identity"]) != _bytes(IDENTITY):
        raise ValueError("Prepared current identity differs from fixed runtime identity")
    return d._rows(schedule)


def _snapshots(source: dict[str, bytes]) -> dict[str, Snapshot]:
    """Rebuild whole inputs from original sources, then check every redundant field."""
    inputs = _load(source[PROPOSAL + "inputs.json"])["cases"]
    fresh = _load(source[PROPOSAL + "fresh-cases.json"])["cases"]
    if _hash(_bytes(fresh)) != "ed59baa91b1f9e55d7e177396a6a1562b11773816479022cf09fd3ceaaf7e81d":
        raise ValueError("Fresh author handoff drift")
    pairs = d._rows(json.loads(source[d.INPUT]))
    originals = {row["id"]: row for row in pairs}
    if len(pairs) != len(originals) or len(originals) != 40:
        raise ValueError("Expected forty unique original inputs")
    longer_name = HERE + "work-review-proposal/authored-longer-input.json"
    longer = _load(source[longer_name])["snapshot"]["authored_longer_context"]
    fresh_by_case = {row["id"]: row for row in fresh}
    mapping = _load(source[HERE + "work-review-proposal/examples.json"])["examples"]
    mappings = {row["case"]: row for row in mapping}
    if set(inputs) != set(CASES) or len(fresh_by_case) != len(fresh) or len(fresh) != 6:
        raise ValueError("Expected thirteen complete unique inputs")
    snapshots: dict[str, Snapshot] = {}
    for case in CASES:
        if case in fresh_by_case:
            raw = fresh_by_case[case]["snapshot"]
            source_name = PROPOSAL + "fresh-cases.json"
            provenance = (
                "New independently Codex-worker-authored synthetic development input; not held out"
            )
        elif case == "authored_longer_context":
            raw = longer
            source_name = longer_name
            provenance = "Unchanged familiar authored-preview input; not held out"
        else:
            pair = originals[case]
            raw = {
                **pair["meeting"],
                "transcript": pair["transcript"],
                "handwritten_text": pair["handwritten_text"],
            }
            source_name = d.INPUT
            provenance = "Unchanged familiar authored-preview input; not held out"
        snapshot = Snapshot(
            title=raw["title"],
            started_at=raw["started_at"],
            attendees=tuple(raw["attendees"]),
            my_name=raw["my_name"],
            transcript=raw["transcript"],
            handwritten_text=raw["handwritten_text"],
        )
        saved = {
            **asdict(snapshot),
            "snapshot_id": snapshot.snapshot_id,
            "sources": [asdict(item) for item in snapshot.sources],
        }
        expected = dict(
            snapshot=saved,
            transcript_sha256=_hash(snapshot.transcript.encode()),
            handwritten_text_sha256=_hash(snapshot.handwritten_text.encode()),
            provenance=provenance,
            source_file=source_name,
            source_file_sha256=_hash(source[source_name]),
        )
        if _bytes(inputs[case]) != _bytes(expected):
            raise ValueError(f"Complete snapshot/source/provenance drift: {case}")
        if case == "authored_longer_context" and _bytes(raw) != _bytes(saved):
            raise ValueError("Original longer snapshot/source identity drift")
        if case not in fresh_by_case and any(
            mappings[case][key] != expected[key]
            if key != "snapshot_id"
            else mappings[case][key] != snapshot.snapshot_id
            for key in ("snapshot_id", "transcript_sha256", "handwritten_text_sha256")
        ):
            raise ValueError("Original authored mapping identity drift")
        snapshots[case] = snapshot
    return snapshots


Stream = capped.Stream
_stream = capped._stream


def _files(
    source: dict[str, bytes], identity: dict[str, Any], generation: str
) -> tuple[dict[str, bytes], tuple[review.Prepared, ...]]:
    if type(generation) is not str or not re.fullmatch(
        "work-review-broader-[0-9a-f]{32}", generation
    ):
        raise ValueError("Invalid host generation identity")
    schedule = _proposal(source)
    snapshots = _snapshots(source)
    packets = tuple(
        review.prepare(snapshots[case], f"{generation}/{slot}")
        for case, slot in zip(SLOT_CASES, SLOTS, strict=True)
    )
    files = {"source/" + name: data for name, data in source.items()}
    files.update(
        {
            "identity.json": _bytes(identity),
            "settings.json": _bytes(_settings()),
            "show-request.json": http.SHOW,
            "snapshots.json": d._snapshot_bytes(snapshots),
            "import-baselines.json": _bytes(LOADED),
            "input-provenance.json": _bytes(
                dict(
                    original_forty_sha256=d.INPUT_HASH,
                    familiar_cases=7,
                    fresh_ai_authored_cases=6,
                    proposal_manifest_sha256=_hash(source[PROPOSAL + "manifest.json"]),
                    criteria_sha256=_hash(source[CRITERIA]),
                    authorization_sha256=_hash(source[AUTHORIZATION]),
                    schema_appended_to_system_only=True,
                    observations=16,
                    planned_additional_observations=list(SLOT_CASES[13:]),
                    held_out=False,
                    authored_selections_sent=False,
                    historical_regrading=False,
                    causal_improvement_claim=False,
                )
            ),
        }
    )
    bindings: dict[str, Any] = {}
    requests = _load(source[PROPOSAL + "requests.json"])["cases"]
    if set(requests) != set(CASES):
        raise ValueError("Expected thirteen independently supplied request bodies")
    for item, packet in zip(schedule, packets, strict=True):
        case, slot, pin = item["case"], item["slot"], item["request_sha256"]
        if packet.snapshot != snapshots[case] or packet.generation_id != f"{generation}/{slot}":
            raise ValueError("Prepared packet differs from complete snapshot/generation")
        packet.validate()
        body = packet.payload()
        body["messages"][0]["content"] += (
            PROMPT_PREFIX
            + json.dumps(body["format"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            + "\n"
        )
        body.update(
            model=http.MODEL,
            stream=True,
            think=True,
            options={"temperature": 1, "num_ctx": 32768, "num_predict": NUM_PREDICT},
        )
        wire = _bytes(body)
        if (
            _hash(wire) != pin
            or pin not in http.CHAT_PINS
            or _bytes(requests[case]["payload"]) != wire
            or requests[case]["request_sha256"] != pin
            or item["snapshot_id"] != packet.snapshot.snapshot_id
        ):
            raise ValueError("Actual wire bytes differ from approved broader-case schema pins")
        snapshot = d._snapshot_bytes({case: packet.snapshot})
        files[f"requests/{slot}.json"] = wire
        files[f"snapshots/{slot}.json"] = snapshot
        bindings[slot] = dict(
            **item,
            temperature=1,
            generation_id=packet.generation_id,
            snapshot_sha256=_hash(snapshot),
            prepared_binding=packet.binding,
            model_neutral_payload_sha256=_hash(packet.payload_json.encode()),
        )
    if (
        set(http.CHAT_PINS) != {row["request_sha256"] for row in schedule}
        or len(http.CHAT_PINS) != 13
    ):
        raise ValueError("Broader child allowlist drift")
    files["schedule.json"] = _bytes(schedule)
    files["bindings.json"] = _bytes(bindings)
    return files, packets


def _manifest(
    commit: str, generation: str, identity: dict[str, Any], files: dict[str, bytes]
) -> dict[str, Any]:
    return dict(
        format="work-review-broader-1",
        candidate_commit=commit,
        generation_id=generation,
        identity=identity,
        settings=_settings(),
        files={name: _hash(data) for name, data in files.items()},
    )


def freeze(output: Path, identity: dict[str, Any]) -> str:
    """Exclusively freeze committed source, declarations and exact wire bytes; no HTTP."""
    output = _safe(output)
    output.mkdir(parents=True, exist_ok=False)
    identity = _identity(identity)
    commit, source = _source()
    generation = f"work-review-broader-{uuid.uuid4().hex}"
    files, _ = _files(source, identity, generation)
    manifest = _manifest(commit, generation, identity, files)
    for name, data in files.items():
        _write(output / name, data)
    _save(output / "manifest.json", manifest)
    return _hash(_bytes(manifest))


def _validate(output: Path, pin: str) -> tuple[dict[str, Any], tuple[review.Prepared, ...]]:
    data = _read(output, "manifest.json")
    if type(pin) is not str or not re.fullmatch("[0-9a-f]{64}", pin) or _hash(data) != pin:
        raise ValueError("Manifest pin drift")
    manifest = _load(data)
    identity = _identity(manifest["identity"])
    commit, source = _source(manifest["candidate_commit"])
    files, packets = _files(source, identity, manifest["generation_id"])
    expected = _manifest(commit, manifest["generation_id"], identity, files)
    if data != _bytes(expected):
        raise ValueError("Frozen manifest/declaration drift")
    inventory = {**expected["files"], "manifest.json": pin}
    if _inventory(output, omit_results=True) != inventory:
        raise ValueError("Frozen source/request/identity/inventory drift")
    return manifest, packets


def _observe(slot: Path, artifact_errors: list[str]) -> Stream:
    stream = _stream(slot / "response")
    interrupt: BaseException | None = None
    for name, value in (
        ("progress.json", stream.progress()),
        ("observed.json", dict(content=stream.content, thinking=stream.thinking)),
    ):
        try:
            _save(slot / name, value)
        except BaseException as error:
            artifact_errors.append(f"{name}: {type(error).__name__}: {error}")
            if not isinstance(error, Exception):
                interrupt = interrupt or error
    if interrupt is not None:
        raise interrupt
    if artifact_errors:
        raise OSError("Progress artifacts incomplete; see artifact_errors")
    return stream


def _remaining(deadline: float, clock: Callable[[], float]) -> float:
    remaining = deadline - clock()
    if remaining <= 0:
        raise TimeoutError("Shared 3600-second deadline reached")
    return remaining


def _checked_exchange(
    method: str,
    endpoint: str,
    request: Path | None,
    directory: Path,
    deadline: float,
    pin: str | None,
    exchange: Exchange,
    clock: Callable[[], float],
) -> bytes:
    _remaining(deadline, clock)
    state = exchange(method, endpoint, request, directory, deadline, pin)
    if state.get("error") or state.get("returncode") != 0 or state.get("timed_out"):
        raise OSError(f"Exchange failed: {state}")
    _remaining(deadline, clock)
    headers = _load(_read(directory, "headers.json"))
    if type(headers.get("status")) is not int or headers["status"] != 200:
        raise ValueError("Expected HTTP 200")
    if (directory / "error.json").exists():
        raise OSError("HTTP child error artifact")
    return _read(directory, "body.raw")


def _gate(
    output: Path,
    pin: str,
    directory: Path,
    deadline: float,
    exchange: Exchange,
    clock: Callable[[], float],
) -> None:
    _remaining(deadline, clock)
    manifest, _ = _validate(output, pin)
    identity = manifest["identity"]
    replies: dict[str, dict[str, Any]] = {}
    for name in ("version", "tags", "show"):
        _remaining(deadline, clock)
        body = _checked_exchange(
            "POST" if name == "show" else "GET",
            "/api/" + name,
            output / "show-request.json" if name == "show" else None,
            directory / name,
            min(deadline, clock() + METADATA_LIMIT),
            _hash(http.SHOW) if name == "show" else None,
            exchange,
            clock,
        )
        replies[name] = _load(body)
    if replies["version"].get("version") != identity["version"]:
        raise ValueError("Live service version drift")
    models = d._rows(replies["tags"].get("models"))
    matches = [
        d.json_helpers._object(m)
        for m in models
        if d.json_helpers._object(m).get("name") == identity["model"]
    ]
    if len(matches) != 1 or matches[0].get("digest") != identity["digest"]:
        raise ValueError("Live model digest drift")
    show = replies["show"]
    if any(
        _bytes(show.get(k)) != _bytes(identity[k])
        for k in ("capabilities", "thinking", "parameters")
    ):
        raise ValueError("Live model capabilities/thinking/defaults drift")
    _validate(output, pin)
    _remaining(deadline, clock)


Assessment = previous.Assessment
_assessment_ready = previous._assessment_ready
_assess = previous._assess


def run(output: Path, approval: str, pin: str, assess: Assessment) -> dict[str, Any]:
    """Return sealed accounting and a separate post-seal observation; consume once."""
    return _run(output, approval, pin, http.exchange, time.monotonic, assess)


def _run(
    output: Path,
    approval: str,
    pin: str,
    exchange: Exchange,
    clock: Callable[[], float],
    assess: Assessment,
) -> dict[str, Any]:
    started = clock()
    deadline = started + LIMIT
    output = _safe(output)
    results = output / "results"
    results.mkdir(exist_ok=False)
    rows: list[dict[str, Any]] = [
        dict(
            slot=slot,
            case=case,
            temperature=1,
            think=True,
            observation=2 if index >= 13 else 1,
            planned_repeat=index >= 13,
            state="unsent",
            transport_complete=False,
            terminal_outcome=None,
            render_saved=False,
            possibly_sent=False,
            request_sha256=wire_pin,
            generation_id=None,
            snapshot_id=None,
            snapshot_sha256=None,
        )
        for index, (slot, case, wire_pin) in enumerate(
            zip(
                SLOTS,
                SLOT_CASES,
                SLOT_PINS,
                strict=True,
            )
        )
    ]
    stop = "capture complete; host assessments recorded; no automated model-quality PASS"
    complete = False
    exhausted = False
    active: dict[str, Any] | None = None
    slot_started = started
    artifact_errors: list[str] = []
    interrupt: BaseException | None = None

    def accounting(boundary: str, *, authoritative: bool) -> dict[str, Any]:
        ended = clock()
        reason = stop
        if exhausted and ended >= deadline:
            reason = "Shared 3600-second deadline during final saving/cleanup"
        elif exhausted and artifact_errors:
            reason = "Capture finalization failed; see artifact_errors"
        return dict(
            authoritative=authoritative,
            accounting_boundary=boundary,
            capture_complete=(
                exhausted
                and all(r["transport_complete"] for r in rows)
                and not artifact_errors
                and ended < deadline
            ),
            answer_complete=(
                complete
                and all(r["render_saved"] for r in rows)
                and not artifact_errors
                and ended < deadline
            ),
            review_complete=(
                complete
                and all(r.get("meaning_review", {}).get("critical") is False for r in rows)
                and not artifact_errors
                and ended < deadline
            ),
            automated_quality_pass=False,
            quality_status=(
                "requires separate all-criteria assessment; completion is not acceptance"
            ),
            attempted=[r["slot"] for r in rows if r["possibly_sent"]],
            rendered=[r["slot"] for r in rows if r["render_saved"]],
            reviewed=[r["slot"] for r in rows if "meaning_review" in r],
            observations_by_case={
                case: [r["slot"] for r in rows if r["case"] == case] for case in CASES
            },
            possibly_sent=sum(r["possibly_sent"] for r in rows),
            slots=[dict(r) for r in rows],
            stop_completed=[r["slot"] for r in rows if r["terminal_outcome"] == "stop"],
            length_censored=[r["slot"] for r in rows if r["terminal_outcome"] == "censored_length"],
            counts={
                "attempted": sum(r["possibly_sent"] for r in rows),
                "stop_completed": sum(r["terminal_outcome"] == "stop" for r in rows),
                "length_censored": sum(r["terminal_outcome"] == "censored_length" for r in rows),
                "failed": sum(r["state"] == "failed" for r in rows),
                "unsent": sum(not r["possibly_sent"] for r in rows),
                "transport_complete": sum(r["transport_complete"] for r in rows),
                "answers": sum(r["render_saved"] for r in rows),
                "meaning_reviews": sum("meaning_review" in r for r in rows),
            },
            failed=[r["slot"] for r in rows if r["state"] == "failed"],
            unsent=[r["slot"] for r in rows if not r["possibly_sent"]],
            stop_reason=reason,
            artifact_errors=list(artifact_errors),
            elapsed=ended - started,
            overrun_seconds=max(0.0, ended - deadline),
            server_compute_cancellation_guaranteed=False,
        )

    try:
        _save(
            results / "running.json",
            dict(
                approval=approval,
                approval_is_authentication=False,
                manifest_sha256=pin,
                started_monotonic=started,
                deadline_monotonic=deadline,
                settings=_settings(),
            ),
        )
        if type(approval) is not str or not approval.strip():
            raise ValueError("Nonempty approval audit context required")
        _assessment_ready(assess)
        _remaining(deadline, clock)
        _, packets = _validate(output, pin)
        bindings = _load(_read(output, "bindings.json"))
        for row in rows:
            row.update(bindings[row["slot"]])
            row["manifest_sha256"] = pin
        _save(results / "slots.json", rows)
        _remaining(deadline, clock)
        for row, packet in zip(rows, packets, strict=True):
            active = row
            slot_started = clock()
            slot = results / row["slot"]
            slot.mkdir()
            _gate(output, pin, slot / "before", deadline, exchange, clock)
            request = _read(output, f"requests/{row['slot']}.json")
            _write(slot / "request.json", request)
            _validate(output, pin)
            _remaining(deadline, clock)
            if _read(slot, "request.json") != request:
                raise ValueError("Actual request drift before generation")
            # Conservative even if spawn fails or the deadline expires before the POST.
            row.update(state="attempted", possibly_sent=True)
            _save(
                slot / "attempt.json",
                dict(
                    possibly_sent=True,
                    slot=row["slot"],
                    case=row["case"],
                    observation=row["observation"],
                    planned_repeat=row["planned_repeat"],
                    prepared_binding=packet.binding,
                    request_sha256=_hash(request),
                    manifest_sha256=pin,
                    generation_id=packet.generation_id,
                    snapshot_id=packet.snapshot.snapshot_id,
                    snapshot_sha256=row["snapshot_sha256"],
                    started_monotonic=clock(),
                ),
            )
            generation_deadline = min(deadline, clock() + GENERATION_LIMIT)
            row["generation_deadline_monotonic"] = generation_deadline
            stream = Stream()
            try:
                _checked_exchange(
                    "POST",
                    "/api/chat",
                    slot / "request.json",
                    slot / "response",
                    generation_deadline,
                    _hash(request),
                    exchange,
                    clock,
                )
            except BaseException as exchange_error:
                if (slot / "response").exists():
                    try:
                        _observe(slot, artifact_errors)
                    except BaseException as saving_error:
                        artifact_errors.append(f"Progress save: {saving_error}")
                        if isinstance(exchange_error, Exception) and not isinstance(
                            saving_error, Exception
                        ):
                            raise
                raise
            else:
                stream = _observe(slot, artifact_errors)
            _remaining(deadline, clock)
            _gate(output, pin, slot / "after", deadline, exchange, clock)
            if _read(slot, "request.json") != request:
                raise ValueError("Actual request changed during generation")
            if artifact_errors:
                raise OSError("Progress artifacts incomplete; see artifact_errors")
            if not stream.progress()["valid"]:
                raise ValueError(f"Invalid stream: {stream.progress()['error']}")
            progress = stream.progress()
            row.update(terminal_outcome=progress["terminal_outcome"])
            if stream.done_reason == "length":
                row.update(
                    state="censored_length",
                    length_counter_status=progress["length_counter_status"],
                    length_cap_match=progress["length_cap_match"],
                )
                row.update(transport_complete=True, elapsed=clock() - slot_started)
                _validate(output, pin)
                _remaining(deadline, clock)
                stop = "Length terminal censored/incomplete; later slots remain unsent"
                active = None
                break
            if "eval_count" in stream.returned and stream.returned["eval_count"] > NUM_PREDICT:
                raise ValueError("Stop terminal eval_count exceeds num_predict=4096")
            row["transport_complete"] = True
            result = review.decode(packet, stream.content)
            markdown = review.render_result(result).encode()
            _save(slot / "result.json", asdict(result))
            _write(slot / "work-review.md", markdown)
            row.update(render_saved=True, result_binding=result.binding)
            # Every saved valid render is assessed, including the final/empty selection.
            verdict = _assess(row["slot"], result, deadline, assess, clock)
            _save(slot / "meaning-review.json", verdict)
            _remaining(deadline, clock)
            row["meaning_review"] = verdict
            if verdict["critical"]:
                raise ValueError("Critical host meaning assessment; later slots remain unsent")
            _validate(output, pin)
            _remaining(deadline, clock)
            row.update(state="stop_completed", elapsed=clock() - slot_started)
            active = None
        exhausted = all(r["state"] == "stop_completed" for r in rows)
        complete = exhausted
    except BaseException as error:
        stop = f"{type(error).__name__}: {error}"
        if active is not None:
            active.update(
                state="failed" if active["possibly_sent"] else "unsent",
                error=stop,
                elapsed=clock() - slot_started,
            )
        if not isinstance(error, Exception):
            interrupt = error
    finally:
        # Best effort after storage errors: never lose all other accounting to one artifact.
        for row in rows:
            slot = results / row["slot"]
            for key, path in (
                ("exchange", slot / "response" / "exchange.json"),
                ("progress", slot / "progress.json"),
            ):
                try:
                    if path.exists():
                        row[key] = _load(_read(path.parent, path.name))
                        if key == "progress" and row[key]["valid"]:
                            row["terminal_outcome"] = row[key]["terminal_outcome"]
                            if row["terminal_outcome"] == "censored_length":
                                row.update(
                                    length_counter_status=row[key]["length_counter_status"],
                                    length_cap_match=row[key]["length_cap_match"],
                                )
                except BaseException as error:
                    artifact_errors.append(f"{row['slot']}/{key}: {type(error).__name__}: {error}")
                    if not isinstance(error, Exception):
                        interrupt = interrupt or error
            try:
                _save(slot / "outcome.json", row)
            except BaseException as error:
                artifact_errors.append(f"{row['slot']}: {type(error).__name__}: {error}")
                if not isinstance(error, Exception):
                    interrupt = interrupt or error
        inventory: dict[str, str] | None = None
        try:
            inventory = _inventory(results)
        except BaseException as error:
            artifact_errors.append(f"Inventory: {type(error).__name__}: {error}")
            if not isinstance(error, Exception):
                interrupt = interrupt or error
        try:
            _save(
                results / "final.json",
                accounting(
                    "pre-save snapshot, before final.json write; consult manifest.json accounting",
                    authoritative=False,
                ),
            )
        except BaseException as saving_error:
            artifact_errors.append(f"Final save: {saving_error}")
            if not isinstance(saving_error, Exception):
                interrupt = interrupt or saving_error
        sealed = False
        seal_started = clock()
        write_started: float | None = None
        write_ended: float | None = None
        final = accounting("unsealed: inventory unavailable", authoritative=False)
        try:
            if inventory is not None:
                if (results / "final.json").exists():
                    inventory["final.json"] = _hash(_read(results, "final.json"))
                final = accounting(
                    "after final.json save and inventory hashing; before manifest.json write",
                    authoritative=True,
                )
                write_started = clock()
                try:
                    _save(
                        results / "manifest.json",
                        dict(files=inventory, accounting=final),
                    )
                finally:
                    write_ended = clock()
                sealed = True
        except BaseException as saving_error:
            artifact_errors.append(f"Seal save/hash: {saving_error}")
            if not isinstance(saving_error, Exception):
                interrupt = interrupt or saving_error
            final = accounting("unsealed: manifest save/hash failed", authoritative=False)
    ended = clock()
    if interrupt is not None:
        raise interrupt
    # Never silently revise accounting after its write-once seal.
    return dict(
        accounting=final,
        post_seal_observation=dict(
            boundary="after manifest write attempt; separate from sealed accounting",
            sealed=sealed,
            seal_attempt_seconds=ended - seal_started,
            manifest_write_seconds=(
                write_ended - write_started
                if write_started is not None and write_ended is not None
                else None
            ),
            completion_eligible=(
                sealed and final["capture_complete"] and not artifact_errors and ended < deadline
            ),
            elapsed=ended - started,
            overrun_seconds=max(0.0, ended - deadline),
            deadline_reached=ended >= deadline,
        ),
    )
