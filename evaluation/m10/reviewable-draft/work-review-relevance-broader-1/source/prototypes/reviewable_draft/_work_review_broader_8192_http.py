"""Thirteen-body broader8192 loopback child; accepted transport mechanics stay unchanged."""

import hashlib
import http.client
import json
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MODEL = "qwen3.5:9b-q4_K_M"
CHAT_PINS = (
    "2ebb932bc5573fa54a2e03ad7124c2a1a38448f2ddd60134f939e158a9ceaa19",
    "18e9be03cdd48439e617867b6e72871f4c6f4f37c1fb8f946df80b6f2f407079",
    "597925696605e91fc2738a80870d7feb8eb2835e76ccf5460175abb2aeb1b8ba",
    "0f2e1f38759650d6489f404a78d7a1a3b69ebbfead7f49dffbd168903e954af7",
    "a3644f7c9ab0a7425b3f6ee949fb42a0725d8f5c36935356e2f204d0b0161aeb",
    "6af1bd92107b9fa31720c517de5bc9d5ab8c49a394310494dbc8cc97e98dd30c",
    "49769b6d3728823ecab5b38091d3018c68887d1ef0044c9e646a82e087498040",
    "ac463103e51eb91cb6d5da16e15b9e5f6ab930037c5eefcb67898802925f60b2",
    "08f9e3f5679b2e14c07dc43120ba20d40abf5a4c6ccf98ac84e14be3cfe2e62a",
    "961d0d58b3e2101cd699d963e9b6164680520b3a8474b5d59221cc6bff7c4b07",
    "a76ab5de22ae0b22afdd84761f25a47032c6c7a2ff856942fb35f21d18af736f",
    "037dcc7a6e76badb981c26d82652b20cad65b6762f83412cea7ee0771877a55c",
    "9a1ae9051272eb55dce483d5f972b79d72200858a502e0a9cd47de42397b8de5",
)

SHOW = json.dumps({"model": MODEL}, sort_keys=True).encode()
# Keep the helper's own import boundary, even when the collector is imported later.
LOADED_SOURCE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def save(path: Path, value: object) -> None:
    with path.open("x") as stream:
        json.dump(value, stream, allow_nan=False, sort_keys=True)
        stream.flush()


def capture(
    method: str,
    endpoint: str,
    request: Path | None,
    output: Path,
    timeout: float,
    pin: str | None,
    *,
    connect: Callable[..., Any] = http.client.HTTPConnection,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Only this explicitly invoked function performs HTTP; no redirects or retries."""
    if (method, endpoint) not in {
        ("GET", "/api/version"),
        ("GET", "/api/tags"),
        ("POST", "/api/show"),
        ("POST", "/api/chat"),
    }:
        raise ValueError("Disallowed endpoint")
    body = request.read_bytes() if request is not None else None
    if method == "GET":
        if body is not None or pin is not None:
            raise ValueError("Metadata GET must have no body")
    elif (
        body is None
        or hashlib.sha256(body).hexdigest() != pin
        or (endpoint == "/api/show" and body != SHOW)
        or (endpoint == "/api/chat" and pin not in CHAT_PINS)
    ):
        raise ValueError("Request differs from fixed wire bytes; not sent")
    origin = clock()
    save(
        output / "origin.json",
        {"clock": "time.monotonic", "monotonic": origin, "utc": datetime.now(UTC).isoformat()},
    )
    connection = connect("127.0.0.1", 11434, timeout=timeout)
    try:
        with (
            (output / "body.raw").open("xb", buffering=0) as raw,
            (output / "chunks.jsonl").open("xb", buffering=0) as chunks,
        ):
            offset = 0

            def record(chunk: bytes) -> None:
                nonlocal offset
                if chunk:
                    received = clock() - origin
                    raw.write(chunk)
                    chunks.write(
                        (
                            json.dumps(dict(offset=offset, length=len(chunk), seconds=received))
                            + "\n"
                        ).encode()
                    )
                    offset += len(chunk)

            connection.request(method, endpoint, body, {"Content-Type": "application/json"})
            response = connection.getresponse()
            save(
                output / "headers.json",
                {"status": response.status, "headers": response.getheaders()},
            )
            while True:
                try:
                    chunk = response.read1(65536)
                except http.client.IncompleteRead as error:
                    record(error.partial)
                    raise
                if not chunk:
                    break
                record(chunk)
            if response.length not in (None, 0):
                raise http.client.IncompleteRead(b"", response.length)
        return 0
    except Exception as error:
        save(output / "error.json", {"error": f"{type(error).__name__}: {error}"})
        return 1
    finally:
        connection.close()


def exchange(
    method: str,
    endpoint: str,
    request: Path | None,
    output: Path,
    deadline: float,
    pin: str | None,
    *,
    spawn: Callable[..., Any] = subprocess.Popen,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Enforce the wall deadline and kill/reap only our HTTP child on failure."""
    output.mkdir(parents=True, exist_ok=False)
    started = clock()
    state: dict[str, Any] = dict(
        started_monotonic=started,
        deadline_monotonic=deadline,
        killed=False,
        reaped=False,
        timed_out=False,
        returncode=None,
        error=None,
        server_compute_cancellation_guaranteed=False,
    )
    child: Any = None
    interrupt: BaseException | None = None
    try:
        remaining = deadline - clock()
        if remaining <= 0:
            raise TimeoutError("Exchange deadline before launch")
        with (
            (output / "stderr.raw").open("xb", buffering=0) as stderr,
            (output / "stdout.raw").open("xb", buffering=0) as stdout,
        ):
            child = spawn(
                [
                    sys.executable,
                    "-I",
                    "-u",
                    str(Path(__file__).resolve()),
                    method,
                    endpoint,
                    "-" if request is None else str(request),
                    str(output),
                    str(remaining),
                    "-" if pin is None else pin,
                ],
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
            )
            remaining = deadline - clock()
            if remaining <= 0:
                raise TimeoutError("Exchange deadline after launch")
            state["returncode"] = child.wait(timeout=remaining)
            state["reaped"] = True
            if state["returncode"] != 0:
                raise OSError(f"HTTP child exited {state['returncode']}")
            if clock() >= deadline:
                raise TimeoutError("Exchange deadline reached")
    except BaseException as error:
        state["error"] = f"{type(error).__name__}: {error}"
        state["timed_out"] = isinstance(error, (TimeoutError, subprocess.TimeoutExpired))
        if child is not None and not state["reaped"]:
            try:
                child.kill()
                state["killed"] = True
            except Exception as cleanup_error:
                state["kill_error"] = f"{type(cleanup_error).__name__}: {cleanup_error}"
            try:
                state["returncode"] = child.wait()
                state["reaped"] = True
            except Exception as cleanup_error:
                state["reap_error"] = f"{type(cleanup_error).__name__}: {cleanup_error}"
        if not isinstance(error, Exception):
            interrupt = error
    finally:
        ended = clock()
        state.update(elapsed=ended - started, overrun_seconds=max(0.0, ended - deadline))
        try:
            save(output / "exchange.json", state)
        except BaseException:
            if interrupt is not None:
                raise interrupt from None
            raise
    if interrupt is not None:
        raise interrupt
    return state


if __name__ == "__main__":
    method, endpoint, request, output, timeout, pin = sys.argv[1:]
    raise SystemExit(
        capture(
            method,
            endpoint,
            None if request == "-" else Path(request),
            Path(output),
            float(timeout),
            None if pin == "-" else pin,
        )
    )
