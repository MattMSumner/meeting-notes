"""Owned wrapper/child processes, without capture or calendar access."""

import os
import signal
import sys
import time
from pathlib import Path


def wrapper(
    directory: Path,
    *,
    exit_status: int | None = None,
    ignore_stop: bool = False,
    finish_delay: float = 0,
) -> Path:
    binary = directory / "notes-capture"
    binary.write_text(
        f"""#!{sys.executable}
import os
import signal
import time
from pathlib import Path

directory = Path({str(directory)!r})
exit_status = {exit_status!r}
(directory / "wrapper.pid").write_text(str(os.getpid()))
child = os.fork()
if child == 0:
    def finish(signum, frame):
        time.sleep({finish_delay!r})
        (directory / "finished").touch()
        os._exit(0)

    handler = signal.SIG_IGN if {ignore_stop!r} else finish
    signal.signal(signal.SIGINT, handler)
    signal.signal(signal.SIGTERM, handler)
    (directory / "child.pid").write_text(str(os.getpid()))
    while True:
        time.sleep(0.01)

while not (directory / "child.pid").exists():
    time.sleep(0.01)
if exit_status is not None:
    if exit_status < 0:
        os.kill(os.getpid(), -exit_status)
    os._exit(exit_status)
signal.signal(signal.SIGINT, signal.SIG_IGN)
signal.signal(signal.SIGTERM, signal.SIG_IGN)
os.waitpid(child, 0)
print("[]", flush=True)
"""
    )
    binary.chmod(0o755)
    return binary


def assert_gone(pid: int) -> None:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.01)
    raise AssertionError(f"owned dummy process {pid} survived cleanup")


def kill_child(directory: Path) -> None:
    """Failure-path test cleanup, restricted to the child this test launched."""
    marker = directory / "child.pid"
    if marker.exists():
        try:
            os.kill(int(marker.read_text()), signal.SIGKILL)
        except ProcessLookupError:
            pass
