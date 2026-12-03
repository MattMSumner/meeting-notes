"""Recording, via the Swift notes-capture binary (see capture/).

notes-capture records the mic to me.wav and system audio to them.wav, and writes
capture.json with each channel's start offset. It stops cleanly on SIGINT."""

import os
import signal
import subprocess
import threading
import time
from pathlib import Path
from types import TracebackType
from typing import IO, Protocol

# How long notes-capture gets to finish writing after being asked to stop.
STOP_TIMEOUT_SECONDS = 30
KILL_TIMEOUT_SECONDS = 5
PROCESS_CHECK_TIMEOUT_SECONDS = 1


class CaptureError(Exception):
    pass


class CaptureStillRunning(CaptureError):
    """Shutdown could not be confirmed; keep the session available for recovery."""


class CaptureNotInstalled(CaptureError):
    def __init__(self, binary: Path) -> None:
        super().__init__(f"notes-capture not found at {binary}. Build it with capture/install.sh.")


class Recorder(Protocol):
    def record(self, directory: Path, stop: threading.Event) -> None:
        """Records into directory until stop is set."""
        ...


class CaptureProcess:
    """An owned session, including descendants of the disclaim wrapper."""

    def __init__(
        self,
        command: list[str],
        *,
        stdout: IO[str] | None = None,
        stderr: IO[str] | None = None,
        stop_timeout: float | None = None,
    ) -> None:
        self.process = subprocess.Popen(
            command, stdout=stdout, stderr=stderr, start_new_session=True
        )
        self.forced = False
        self.stop_timeout = STOP_TIMEOUT_SECONDS if stop_timeout is None else stop_timeout

    def __enter__(self) -> "CaptureProcess":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            self.stop()
        except BaseException as failure:
            if not isinstance(error, (KeyboardInterrupt, SystemExit)):
                raise
            error.add_note(f"Capture cleanup failed: {failure}")

    def exited(self) -> bool:
        # Do not poll()/wait() yet: an unreaped leader pins the process-group ID,
        # preventing later cleanup signals from reaching a reused, unrelated group.
        try:
            return (
                os.waitid(os.P_PID, self.process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
                is not None
            )
        except OSError as error:
            raise CaptureStillRunning(f"Couldn't observe capture exit: {error}") from error

    def _running(self) -> bool:
        result = subprocess.run(
            ["ps", "-axo", "pgid=,stat="],
            capture_output=True,
            text=True,
            timeout=PROCESS_CHECK_TIMEOUT_SECONDS,
        )
        if result.returncode != 0 or not result.stdout.strip():
            raise CaptureStillRunning("Couldn't check the capture process group")
        running = False
        for row in result.stdout.splitlines():
            fields = row.split()
            if len(fields) != 2:
                raise CaptureStillRunning("Couldn't read the capture process group")
            group, state = fields
            # Defunct descendants cannot record, and only their parent can reap them.
            if int(group) == self.process.pid and not state.startswith("Z"):
                running = True
        return running

    def _signal(self, sig: signal.Signals) -> None:
        self.exited()  # verify ownership without reaping, even if the wrapper died
        try:
            os.killpg(self.process.pid, sig)
        except ProcessLookupError:
            pass

    def _wait(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while self._running():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(0.05, remaining))
        return True

    def stop(self) -> None:
        try:
            self.exited()
            if self._running():
                self._signal(signal.SIGINT)
                if not self._wait(self.stop_timeout):
                    self.forced = True
                    self._signal(signal.SIGKILL)
                    if not self._wait(KILL_TIMEOUT_SECONDS):
                        raise CaptureStillRunning("Capture is still running after shutdown")
            self.process.wait(timeout=KILL_TIMEOUT_SECONDS)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise CaptureStillRunning(f"Couldn't confirm capture shutdown: {error}") from error
        finally:
            # Reap a dead wrapper on failure too. Never signal the group after this.
            try:
                self.process.wait(timeout=0)
            except subprocess.TimeoutExpired:
                pass


class CaptureRecorder:
    def __init__(self, binary: Path) -> None:
        self.binary = binary

    def _command(self, *args: str) -> list[str]:
        if not self.binary.is_file():
            raise CaptureNotInstalled(self.binary)
        return [str(self.binary), *args]

    def record(self, directory: Path, stop: threading.Event) -> None:
        # Its own process group: notes-capture relaunches itself (see Responsibility.swift),
        # so stopping it, or killing it if it hangs, has to reach the child that holds the
        # mic too, not just the parent. It also means a terminal's Ctrl-C reaches only us;
        # we pass it on. stderr is inherited, so its status and warnings reach the terminal.
        with CaptureProcess(self._command("record", "--out", str(directory))) as capture:
            while not stop.wait(0.25) and not capture.exited():
                pass
        if capture.process.returncode != 0:
            raise CaptureError(f"notes-capture exited with status {capture.process.returncode}")
        if capture.forced:
            raise CaptureError("notes-capture required SIGKILL during shutdown")

    def check(self) -> int:
        """Runs `notes-capture check`, which prints its own results. Returns its status."""
        return subprocess.run(self._command("check")).returncode
