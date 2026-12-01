"""Full sixteen-slot relevance regression with a single-use host-assessed capture."""

# pyright: reportPrivateUsage=false

import json
import re
import signal
import subprocess
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import _work_review_relevance_broader_http as http
from . import action_diagnostic as d
from . import runtime_probe as runtime
from . import work_review as review
from . import work_review_broader as broader
from . import work_review_broader_8192 as inherited
from . import work_review_completion as completion
from . import work_review_relevance as relevance

ROOT = Path(__file__).resolve().parents[2]
HERE = runtime.HERE
CASES = inherited.CASES
SLOT_CASES = inherited.SLOT_CASES
SLOTS = tuple(f"{index:02}-{case}" for index, case in enumerate(SLOT_CASES, 1))
SLOT_PINS = tuple(http.CHAT_PINS[CASES.index(case)] for case in SLOT_CASES)
PROMPT_PREFIX = broader.PROMPT_PREFIX
PROPOSAL = broader.PROPOSAL
ANALYSIS = "evaluation/m10/reviewable-draft/work-review-relevance-broader-1-analysis/"
CRITERIA = ANALYSIS + "criteria.json"
AUTHORIZATION = ANALYSIS + "authorization.json"
REQUESTS = ANALYSIS + "requests.json"
REFERENCE = ANALYSIS + "identity-reference.json"
EXPECTED_IDENTITY = "evaluation/m10/reviewable-draft/work-review-broader-1/identity.json"
PROMPT = ANALYSIS + "prompt.txt"
PRIOR_REQUESTS = inherited.REQUESTS
NUM_PREDICT = 8192
DECLARATION = HERE + "WORK_REVIEW_RELEVANCE_BROADER.md"
ACCEPTED = {
    **relevance.ACCEPTED,
    "prototypes/reviewable_draft/work_review_relevance.py": (
        "c37736bda84929c5236a822389b712bd6127d568c74d0031e84b58acbfc73972"
    ),
    "prototypes/reviewable_draft/_work_review_relevance_http.py": (
        "8b9c2b7e37752c894f9811dc6bb25ff37f389d4961aa2fc58014ea8934d4f0a5"
    ),
    "prototypes/reviewable_draft/test_work_review_relevance.py": (
        "5f98f085f59dc6eae7668b4e9d48f0c84246a44f2ab225f5b82a2817d2fab95d"
    ),
    "prototypes/reviewable_draft/test_work_review_relevance_http.py": (
        "2e976a2624d6569d087ea4e00009f749ab3fe0f68b2b06fa357e9b82f52cf88e"
    ),
    "prototypes/reviewable_draft/WORK_REVIEW_RELEVANCE.md": (
        "9107493c9b734d081c954a383c53d798f1148e541bdbe58be3b64249527123a7"
    ),
    "evaluation/m10/reviewable-draft/work-review-relevance-broader-1-analysis/authorization.json": (
        "40d6d4fc3aaaf6de5b7128e0ad5d6a64e91f9a3fab807f30b345d2d129f2c3a7"
    ),
    "evaluation/m10/reviewable-draft/work-review-relevance-broader-1-analysis/criteria.json": (
        "52224acfe446c2ae1c79593febee73bf6c1a337953b1e29d10cc62a8a36732f6"
    ),
    REFERENCE: ("e58cfc015898fe9676aa61d4830ae648c7821f05cc76b4c5a8788143bdb67984"),
    "evaluation/m10/reviewable-draft/work-review-relevance-broader-1-analysis/prompt.txt": (
        "d2a9dc25f42a29fc13677636a40b003bc4f38794401743221d9687688d0e02d5"
    ),
    "evaluation/m10/reviewable-draft/work-review-relevance-broader-1-analysis/requests.json": (
        "c640280de9882a4e9a860f21c675f10b0142c11eedd7709cfab6e657827f6b0f"
    ),
}

RUNTIME = (
    *relevance.RUNTIME,
    HERE + "work_review_relevance_broader.py",
    HERE + "_work_review_relevance_broader_http.py",
)
NAMES = tuple(
    dict.fromkeys(
        (
            *relevance.NAMES,
            *ACCEPTED,
            *RUNTIME,
            DECLARATION,
            HERE + "test_work_review_relevance_broader.py",
            HERE + "test_work_review_relevance_broader_http.py",
        )
    )
)
LOADED = {
    **relevance.LOADED,
    HERE + "work_review_relevance_broader.py": d._hash(Path(__file__).read_bytes()),
    HERE + "_work_review_relevance_broader_http.py": http.LOADED_SOURCE_SHA256,
}
LIMIT, GENERATION_LIMIT, METADATA_LIMIT = 5400, 360, 10
IDENTITY = runtime.IDENTITY
_bytes, _hash, _load = d._bytes, d._hash, runtime._load
_safe, _read, _write = runtime._safe, runtime._read, runtime._write
_inventory, _identity = runtime._inventory, runtime._identity
Exchange = runtime.Exchange
_snapshots = broader._snapshots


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
    # Later launch/audit files are legitimate siblings, outside the five declaration pins.
    analysis = _safe(ROOT / ANALYSIS)
    for path in analysis.rglob("*"):
        _safe(path)
        if any(part.startswith(".") for part in path.relative_to(analysis).parts):
            raise ValueError("Hidden relevance analysis path")
        if not path.is_file() and not path.is_dir():
            raise ValueError("Analysis artifacts must be ordinary files/directories")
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
        contract="work-review-relevance-broader-1",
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
        metadata_exchanges_maximum=96,
        prefreeze_live_calls=0,
        retries=0,
        warmups=0,
        replacement_requests=0,
        resumption=False,
        unused_budget_transfer=False,
        planned_repeats=3,
        seed_override=None,
        server_compute_cancellation_guaranteed=False,
    )


def _proposal(source: dict[str, bytes]) -> list[dict[str, Any]]:
    # Validate the closed thirteen-case proposal without invoking its freeze or runner.
    broader._proposal(source)
    for name, pin in ACCEPTED.items():
        if _hash(source[name]) != pin:
            raise ValueError(f"Accepted inherited/relevance source/declaration drift: {name}")
    criteria, authorization, requests, reference = (
        _load(source[name]) for name in (CRITERIA, AUTHORIZATION, REQUESTS, REFERENCE)
    )
    schedule = requests["fixed_schedule"]
    budget = dict(
        generation_requests=16,
        unique_cases=13,
        overall_seconds=LIMIT,
        per_generation_seconds=GENERATION_LIMIT,
        per_metadata_seconds=METADATA_LIMIT,
        retries=0,
        warmups=0,
        replacement_requests=0,
        resumption=False,
        unused_budget_transfer=False,
        planned_repeats=3,
        model=http.MODEL,
        think=True,
        stream=True,
        temperature=1,
        num_ctx=32768,
        num_predict=NUM_PREDICT,
        seed_override=None,
        chief_review_between_requests=True,
        metadata_exchanges_maximum=96,
        prefreeze_live_calls=0,
    )
    if (
        authorization["approved"] is not True
        or _bytes(budget) != _bytes(authorization["budget"])
        or _bytes(budget) != _bytes(criteria["request_budget"])
        or _bytes(schedule) != _bytes(criteria["schedule"])
        or _bytes(schedule) != _bytes(authorization["fixed_schedule"])
        or tuple(row["slot"] for row in schedule) != SLOTS
        or tuple(row["case"] for row in schedule) != SLOT_CASES
        or tuple(row["request_sha256"] for row in schedule) != SLOT_PINS
        or any(
            row["observation"] != 1 + (index >= 13) or row["planned_repeat"] is not (index >= 13)
            for index, row in enumerate(schedule)
        )
        or set(criteria["cases"]) != set(CASES)
        or set(requests["cases"]) != set(CASES)
        or _bytes(criteria["cases"])
        != _bytes({case: _load(source[inherited.CRITERIA])["cases"][case] for case in CASES})
    ):
        raise ValueError("Fixed sixteen-slot relevance regression schedule/budget drift")
    if (
        _bytes(reference["identity"]) != _bytes(IDENTITY)
        or source[EXPECTED_IDENTITY] != _bytes(IDENTITY)
        or reference["source"] != EXPECTED_IDENTITY
        or reference["source_sha256"] != _hash(source[EXPECTED_IDENTITY])
    ):
        raise ValueError("Frozen expected historical identity drift")
    for declaration in (criteria, authorization, requests):
        for name, pin in declaration["source_sha256"].items():
            if _hash(source[name]) != pin:
                raise ValueError("Relevance declaration source pin drift")
    return d._rows(schedule)


# These helpers are pure; keep their entire imported source closure pinned.
Stream = completion.Stream
_stream = completion._stream


def _files(
    source: dict[str, bytes], identity: dict[str, Any], generation: str
) -> tuple[dict[str, bytes], tuple[review.Prepared, ...]]:
    if type(generation) is not str or not re.fullmatch(
        "work-review-relevance-broader-[0-9a-f]{32}", generation
    ):
        raise ValueError("Invalid host generation identity")
    schedule = _proposal(source)
    if source[PROMPT] != source[relevance.PROMPT]:
        raise ValueError("Accepted revised relevance prompt drift")
    all_snapshots = _snapshots(source)
    snapshots = {case: all_snapshots[case] for case in CASES}
    identity = _identity(identity)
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
                    familiar_cases=13,
                    familiar_ai_authored_development_cases=True,
                    proposal_manifest_sha256=_hash(source[PROPOSAL + "manifest.json"]),
                    criteria_sha256=_hash(source[CRITERIA]),
                    authorization_sha256=_hash(source[AUTHORIZATION]),
                    schema_appended_to_system_only=True,
                    prompt_sha256=_hash(source[PROMPT]),
                    original_prepared_packets_unchanged=True,
                    actual_wire_recorded_separately=True,
                    only_wire_change="messages[0].content prompt prefix",
                    reliability_claim=False,
                    observations=16,
                    planned_additional_observations=list(SLOT_CASES[13:]),
                    expected_identity_sha256=_hash(source[EXPECTED_IDENTITY]),
                    held_out=False,
                    authored_selections_sent=False,
                    historical_regrading=False,
                    causal_improvement_claim=False,
                )
            ),
        }
    )
    bindings: dict[str, Any] = {}
    requests = _load(source[REQUESTS])["cases"]
    prior_requests = _load(source[PRIOR_REQUESTS])["cases"]
    focused_requests = _load(source[relevance.REQUESTS])["cases"]
    if set(requests) != set(CASES):
        raise ValueError("Expected thirteen independently supplied request bodies")
    for item, packet in zip(schedule, packets, strict=True):
        case, slot, pin = item["case"], item["slot"], item["request_sha256"]
        if packet.snapshot != snapshots[case] or packet.generation_id != f"{generation}/{slot}":
            raise ValueError("Prepared packet differs from complete snapshot/generation")
        packet.validate()
        body = packet.payload()
        appendix = (
            PROMPT_PREFIX
            + json.dumps(body["format"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            + "\n"
        )
        if body["messages"][0]["content"] != review.PROMPT:
            raise ValueError("Original model-neutral prompt drift")
        prompt = source[PROMPT].decode("utf-8", errors="strict")
        body["messages"][0]["content"] = prompt + appendix
        body.update(
            model=http.MODEL,
            stream=True,
            think=True,
            options={"temperature": 1, "num_ctx": 32768, "num_predict": NUM_PREDICT},
        )
        prior = prior_requests[case]
        changed = _load(_bytes(prior["payload"]))
        if changed["messages"][0] != {"role": "system", "content": review.PROMPT + appendix}:
            raise ValueError("Prior request prompt/schema appendix drift")
        changed["messages"][0]["content"] = prompt + appendix
        declared = requests[case]
        if (
            _bytes(changed) != _bytes(body)
            or _hash(_bytes(prior["payload"])) != prior["request_sha256"]
            or declared["prior_request_sha256"] != prior["request_sha256"]
            or declared["snapshot_id"] != packet.snapshot.snapshot_id
            or declared["only_payload_change"]
            != "messages[0].content prompt prefix; identical appended schema and all other fields"
        ):
            raise ValueError("Request must differ only in the declared system prompt prefix")
        wire = _bytes(body)
        if (
            _hash(wire) != pin
            or pin not in http.CHAT_PINS
            or _bytes(requests[case]["payload"]) != wire
            or requests[case]["request_sha256"] != pin
            or item["snapshot_id"] != packet.snapshot.snapshot_id
        ):
            raise ValueError("Actual wire bytes differ from approved relevance-case schema pins")
        if case in relevance.CASES and (
            _bytes(focused_requests[case]["payload"]) != wire
            or focused_requests[case]["request_sha256"] != pin
        ):
            raise ValueError("Overlapping focused relevance wire drift")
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
            prior_request_sha256=prior["request_sha256"],
            prompt_sha256=_hash(source[PROMPT]),
            actual_wire_sha256=_hash(wire),
        )
    if (
        set(http.CHAT_PINS) != {row["request_sha256"] for row in schedule}
        or len(http.CHAT_PINS) != 13
    ):
        raise ValueError("Relevance child allowlist drift")
    files["schedule.json"] = _bytes(schedule)
    files["bindings.json"] = _bytes(bindings)
    return files, packets


def _manifest(
    commit: str, generation: str, identity: dict[str, Any], files: dict[str, bytes]
) -> dict[str, Any]:
    return dict(
        format="work-review-relevance-broader-1",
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
    generation = f"work-review-relevance-broader-{uuid.uuid4().hex}"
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
        raise TimeoutError("Shared 5400-second deadline reached")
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


Assessment = Callable[[str, review.Result, float], dict[str, Any]]


def _assessment_ready(assess: Assessment) -> None:
    if not callable(assess):
        raise TypeError("Explicit Chief-owned assessment callback required")
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("Bounded host assessment requires the main thread")
    if signal.getitimer(signal.ITIMER_REAL) != (0.0, 0.0):
        raise RuntimeError("Host assessment cannot replace an existing real-time timer")


def _assess(
    slot: str,
    result: review.Result,
    deadline: float,
    assess: Assessment,
    clock: Callable[[], float],
) -> dict[str, Any]:
    _assessment_ready(assess)
    remaining = _remaining(deadline, clock)
    previous = signal.getsignal(signal.SIGALRM)

    def expired(_signum: int, _frame: object) -> None:
        raise TimeoutError("Shared 5400-second deadline during host assessment")

    signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, remaining)
        verdict = assess(slot, result, deadline)
        _remaining(deadline, clock)
        if (
            type(verdict) is not dict
            or set(verdict) != {"critical", "assessment"}
            or type(verdict["critical"]) is not bool
            or type(verdict["assessment"]) is not str
            or not verdict["assessment"].strip()
        ):
            raise ValueError(
                "Host assessment needs exactly critical:bool and nonblank assessment:str"
            )
        return dict(verdict)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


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
            observation=1 + (index >= 13),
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
            zip(SLOTS, SLOT_CASES, SLOT_PINS, strict=True)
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
            reason = "Shared 5400-second deadline during final saving/cleanup"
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
                raise ValueError("Stop terminal eval_count exceeds num_predict=8192")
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
