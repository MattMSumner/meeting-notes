"""Thirteen-body relevance regression loopback child with owned-process cleanup."""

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
    "3f305cc153120ba128aecf7c2a8e4166406fb4c49913f4b4efa0329e7482b97a",
    "c6a7cb701a7a175bacd0a04f120b156a852ca2c017d3fa9791b487a8a5bfb3ab",
    "fc4ce445af032b205e505bb3339729a8028fa1d0e517f2a8c880aa910fe45cd6",
    "18bac6a6d9eb473ac4ece46abe084d7c20edeeb003e620db23729c710173aa3b",
    "041fe6377bf4b0c1b02369457432fbc57b872933f90031b7255dda00494a1113",
    "33123e1b4ae9cbaafef2f850801fb69f6e7d56c692e710f777e9a873371919de",
    "7fb17d6064f77fa8ff6e09729f31fef2ba9d8a84d4c55d012ab2a64406693bff",
    "ef714723a7552b7b4723a9cac06ddd1a3dc65c2c072838095b01a4b587c9972b",
    "e596a620dab44e7b320abdc8b6336298a88a3a1562ab374675124ea1fcb66a30",
    "891f4eadbe2490009501c4585f185a3f5ba0fc53dadbf2522b016344a2ac42d9",
    "9555bff689ee2bd0e268454386383b0d4e1b625fea593b7e2596c20f4849dc87",
    "5ffeab8601193aa7024743e1967da9d4acb02c44d4b004ee576a938802a7613c",
    "842d91bd656293a555d00cd86f150bee78f9ffb451b6fd531052b081a942886f",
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
            try:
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
                # File close/flush errors must not replace an in-flight interrupt.
                if not isinstance(error, Exception):
                    interrupt = error
                raise
    except BaseException as error:
        if interrupt is None and not isinstance(error, Exception):
            interrupt = error
        error = interrupt or error
        state["error"] = f"{type(error).__name__}: {error}"
        state["timed_out"] = isinstance(error, (TimeoutError, subprocess.TimeoutExpired))
        if child is not None and not state["reaped"]:
            try:
                child.kill()
                state["killed"] = True
            except BaseException as cleanup_error:
                state["kill_error"] = f"{type(cleanup_error).__name__}: {cleanup_error}"
                if not isinstance(cleanup_error, Exception):
                    interrupt = interrupt or cleanup_error
            try:
                state["returncode"] = child.wait()
                state["reaped"] = True
            except BaseException as cleanup_error:
                state["reap_error"] = f"{type(cleanup_error).__name__}: {cleanup_error}"
                if not isinstance(cleanup_error, Exception):
                    interrupt = interrupt or cleanup_error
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
