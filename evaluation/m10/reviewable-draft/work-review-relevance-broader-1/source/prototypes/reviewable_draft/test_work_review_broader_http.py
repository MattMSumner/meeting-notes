"""The new child owns exactly thirteen broader wire bodies; all connections/processes are fake."""

# pyright: reportPrivateUsage=false

import http.client
import json
from pathlib import Path
from typing import Any

import pytest

from . import _stream_http as old
from . import _work_review_broader_http as h
from . import work_review_broader as p
from .test_stream_http import Child, Connection, Response


def bodies() -> list[bytes]:
    source = {name: (p.ROOT / name).read_bytes() for name in p.NAMES}
    files, _ = p._files(source, p.IDENTITY, "work-review-broader-" + "a" * 32)
    return [files[f"requests/{slot}.json"] for slot in p.SLOTS]


@pytest.mark.parametrize("index", range(13))
def test_child_accepts_each_exact_work_review_body_and_fixed_loopback(
    tmp_path: Path, index: int
) -> None:
    body = bodies()[index]
    request = tmp_path / "request.json"
    request.write_bytes(body)
    connection = Connection(Response([b"first\n\xc3", b"\xa9last\n"]))

    def connect(host: str, port: int, *, timeout: float) -> Connection:
        assert (host, port, timeout) == ("127.0.0.1", 11434, 5)
        return connection

    assert (
        h.capture("POST", "/api/chat", request, tmp_path, 5, h.CHAT_PINS[index], connect=connect)
        == 0
    )
    assert connection.calls == [("POST", "/api/chat", body)] and connection.closed
    assert (tmp_path / "body.raw").read_bytes() == b"first\n\xc3\xa9last\n"
    assert len((tmp_path / "chunks.jsonl").read_bytes().splitlines()) == 2
    assert json.loads((tmp_path / "headers.json").read_bytes())["status"] == 200


@pytest.mark.parametrize("failure", ["timeout", "interrupt", "wait", "spawn", "none"])
def test_parent_launches_new_child_source_once_and_keeps_kill_reap_protocol(
    tmp_path: Path, failure: str
) -> None:
    child = Child(failure)
    calls: list[list[str]] = []

    def spawn(command: list[str], **kwargs: Any) -> Child:
        calls.append(command)
        assert command[1:3] == ["-I", "-u"]
        assert command[3] == str(Path(h.__file__).resolve()) != str(Path(old.__file__).resolve())
        if failure == "spawn":
            raise OSError("Synthetic spawn failure")
        (Path(command[-3]) / "body.raw").write_bytes(b"partial")
        kwargs["stderr"].write(b"synthetic")
        return child

    output = tmp_path / "exchange"
    if failure == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            h.exchange("GET", "/api/version", None, output, 10, None, spawn=spawn, clock=lambda: 1)
    else:
        h.exchange("GET", "/api/version", None, output, 10, None, spawn=spawn, clock=lambda: 1)
    state = json.loads((output / "exchange.json").read_bytes())
    assert len(calls) == 1
    assert state["killed"] == child.killed == (failure in ("timeout", "interrupt", "wait"))
    assert state["reaped"] == (failure != "spawn")
    assert state["server_compute_cancellation_guaranteed"] is False


@pytest.mark.parametrize("failure", ["headers", "partial", "length"])
def test_new_child_preserves_partial_read_errors_and_closes_connection(
    tmp_path: Path,
    failure: str,
) -> None:
    response = Response([b"saved", http.client.IncompleteRead(b"tail", 4)])
    if failure == "length":
        response = Response([b"saved"])
        response.length = 3
    connection = Connection(response)
    connection.header_error = failure == "headers"
    assert (
        h.capture(
            "GET",
            "/api/tags",
            None,
            tmp_path,
            1,
            None,
            connect=lambda *_a, **_k: connection,
        )
        == 1
    )
    assert (tmp_path / "body.raw").read_bytes() == (
        b"" if failure == "headers" else b"savedtail" if failure == "partial" else b"saved"
    )
    assert (tmp_path / "error.json").exists() and connection.closed


@pytest.mark.parametrize("save_failure", [OSError, SystemExit])
def test_original_interrupt_wins_over_exchange_accounting_save_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    save_failure: type[BaseException],
) -> None:
    child = Child("interrupt")

    def fail_save(_path: Path, _value: object) -> None:
        raise save_failure("Authored storage failure")

    monkeypatch.setattr(h, "save", fail_save)
    with pytest.raises(KeyboardInterrupt):
        h.exchange(
            "GET",
            "/api/version",
            None,
            tmp_path / "exchange",
            10,
            None,
            spawn=lambda *_a, **_k: child,
            clock=lambda: 1,
        )
    assert child.killed and child.waits == [9, None]


def test_expired_new_exchange_cannot_spawn(tmp_path: Path) -> None:
    def forbidden(*_a: Any, **_k: Any) -> Any:
        pytest.fail("Expired exchange cannot launch")

    state = h.exchange(
        "GET",
        "/api/version",
        None,
        tmp_path / "expired",
        1,
        None,
        spawn=forbidden,
        clock=lambda: 2,
    )
    assert state["timed_out"] and not state["reaped"] and state["overrun_seconds"] == 1


@pytest.mark.parametrize("endpoint", ["/api/version", "/api/tags", "/api/show"])
def test_only_fixed_bodyless_gets_and_model_only_show_are_allowed(
    tmp_path: Path,
    endpoint: str,
) -> None:
    request = tmp_path / "request.json" if endpoint == "/api/show" else None
    if request is not None:
        request.write_bytes(h.SHOW)
    connection = Connection(Response([b"{}\n"]))
    assert (
        h.capture(
            "POST" if request else "GET",
            endpoint,
            request,
            tmp_path,
            5,
            p._hash(h.SHOW) if request else None,
            connect=lambda *_a, **_k: connection,
        )
        == 0
    )
    assert connection.closed


@pytest.mark.parametrize(
    "kind",
    [
        "old",
        "writing",
        "seed",
        "appendix",
        "format",
        "options",
        "canonical",
        "wrong_pin",
        "other_allowed_pin",
        "show_extra",
        "endpoint",
        "get_body",
    ],
)
def test_new_policy_refuses_modified_bodies_and_wrong_slot_pin_before_connect(
    tmp_path: Path, kind: str
) -> None:
    body = bodies()[0]
    endpoint, method = "/api/chat", "POST"
    if kind == "old":
        source = {name: (p.ROOT / name).read_bytes() for name in p.baseline.NAMES}
        files, _ = p.baseline._files(source, p.IDENTITY, "work-review-schema-" + "b" * 32)
        body = files[f"requests/{p.baseline.SLOTS[0]}.json"]
        # The old T1 control is outside these thirteen cases.
    elif kind in ("writing", "seed", "appendix", "format", "options"):
        value = p._load(body)
        if kind == "writing":
            value["messages"][1]["content"] += "Original writing"
        elif kind == "seed":
            value["options"]["seed"] = 1
        elif kind == "appendix":
            value["messages"][0]["content"] += "Select something"
        elif kind == "format":
            value["format"]["properties"]["groups"]["minItems"] = 1
        else:
            value["options"]["num_predict"] = 4097
        body = p._bytes(value)
    elif kind == "canonical":
        body += b"\n"
    elif kind == "show_extra":
        endpoint, body = "/api/show", b'{"model":"qwen3.5:9b-q4_K_M","verbose":true}'
    elif kind == "endpoint":
        endpoint = "/api/pull"
    elif kind == "get_body":
        endpoint, method = "/api/tags", "GET"
    request = tmp_path / "request.json"
    request.write_bytes(body)
    pin = (
        "f" * 64
        if kind == "wrong_pin"
        else h.CHAT_PINS[1]
        if kind == "other_allowed_pin"
        else p._hash(body)
    )

    def forbidden(*_a: Any, **_k: Any) -> Any:
        pytest.fail("Policy must reject before connect")

    with pytest.raises(ValueError):
        h.capture(method, endpoint, request, tmp_path, 1, pin, connect=forbidden)
    assert not (tmp_path / "origin.json").exists()


def test_own_helper_policy_has_thirteen_unique_bodies_and_no_global_mutation() -> None:
    assert len(h.CHAT_PINS) == len(set(h.CHAT_PINS)) == 13
    assert p.baseline.http.CHAT_PINS[0] not in h.CHAT_PINS
    assert p.baseline.http.CHAT_PINS[1:] == (h.CHAT_PINS[1], h.CHAT_PINS[3])
    assert p.baseline.LIMIT == 540 and len(p.baseline.SLOTS) == 3
    assert p._stream is p.capped._stream and p.Stream is p.capped.Stream
    assert h.capture is not p.baseline.http.capture and h.exchange is not p.baseline.http.exchange
