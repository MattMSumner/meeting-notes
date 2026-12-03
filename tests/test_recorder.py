"""CaptureRecorder against a stand-in for notes-capture: a shell script that records
until SIGINT like the real one, without needing audio hardware or permissions."""

import os
import signal
import subprocess
import threading
import time
from pathlib import Path

import pytest
from capture_double import assert_gone, kill_child, wrapper

from meeting_notes import recorder
from meeting_notes.recorder import (
    CaptureError,
    CaptureNotInstalled,
    CaptureProcess,
    CaptureRecorder,
    CaptureStillRunning,
)

FAKE_CAPTURE = """#!/bin/sh
# Usage like notes-capture: record --out DIR | check
case "$1" in
  check) echo "checked" > "$CHECK_MARKER"; exit "${CHECK_STATUS:-0}" ;;
esac
out="$3"
echo "audio" > "$out/me.wav"
trap 'echo "{}" > "$out/capture.json"; exit 0' INT
touch "$out/ready"
while :; do sleep 0.02; done
"""


def stop_when_ready(marker: Path) -> threading.Event:
    """A stop event set once the stand-in has created `marker`, i.e. is set up.

    Stopping at a fixed delay raced the stand-in's own setup on a busy machine."""
    stop = threading.Event()

    def wait_then_stop() -> None:
        deadline = time.monotonic() + 10
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        stop.set()

    threading.Thread(target=wait_then_stop, daemon=True).start()
    return stop


def wait_for_exit(capture: CaptureProcess) -> None:
    deadline = time.monotonic() + 10
    while not capture.exited():
        assert time.monotonic() < deadline, "dummy wrapper did not exit"
        time.sleep(0.01)


@pytest.fixture
def fake_capture(tmp_path: Path) -> Path:
    binary = tmp_path / "notes-capture"
    binary.write_text(FAKE_CAPTURE)
    binary.chmod(0o755)
    return binary


def test_records_until_stopped_then_lets_capture_finish_writing(fake_capture: Path, tmp_path: Path):
    out = tmp_path / "meeting"
    out.mkdir()

    CaptureRecorder(fake_capture).record(out, stop_when_ready(out / "ready"))

    assert (out / "me.wav").is_file()
    # Written by the SIGINT handler, so the recorder waited for a clean shutdown.
    assert (out / "capture.json").is_file()


def test_capture_exiting_cleanly_on_its_own_is_fine(tmp_path: Path):
    # Ctrl-C in a terminal reaches notes-capture directly, so it can exit first.
    binary = tmp_path / "notes-capture"
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)

    CaptureRecorder(binary).record(tmp_path, threading.Event())


def test_capture_failing_raises(tmp_path: Path):
    binary = tmp_path / "notes-capture"
    binary.write_text("#!/bin/sh\nexit 3\n")
    binary.chmod(0o755)

    with pytest.raises(CaptureError, match="status 3"):
        CaptureRecorder(binary).record(tmp_path, threading.Event())


def test_missing_binary_explains_how_to_build_it(tmp_path: Path):
    with pytest.raises(CaptureNotInstalled, match="capture/install.sh"):
        CaptureRecorder(tmp_path / "nope").record(tmp_path, threading.Event())


@pytest.mark.parametrize("status", [0, 1])
def test_check_runs_capture_check_and_returns_its_status(
    fake_capture: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int
):
    marker = tmp_path / "checked"
    monkeypatch.setenv("CHECK_MARKER", str(marker))
    monkeypatch.setenv("CHECK_STATUS", str(status))

    assert CaptureRecorder(fake_capture).check() == status
    assert marker.is_file()


HUNG_CAPTURE = """#!/bin/sh
# Like notes-capture's relaunch: a parent waiting on a child. Both ignore SIGINT, so
# asking them to stop times out and the recorder has to force-kill.
trap '' INT
sh -c 'trap "" INT; echo $$ > "$CHILD_PID"; while :; do sleep 0.05; done' &
wait
"""


def test_force_kill_after_timeout_reaches_the_relaunched_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    binary = tmp_path / "notes-capture"
    binary.write_text(HUNG_CAPTURE)
    binary.chmod(0o755)
    child_pid_file = tmp_path / "child.pid"
    monkeypatch.setenv("CHILD_PID", str(child_pid_file))
    monkeypatch.setattr("meeting_notes.recorder.STOP_TIMEOUT_SECONDS", 0.5)

    with pytest.raises(CaptureError):
        CaptureRecorder(binary).record(tmp_path, stop_when_ready(child_pid_file))

    child = int(child_pid_file.read_text())
    for _ in range(50):  # the kernel reaps it shortly after SIGKILL
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(0.02)
    else:
        os.kill(child, signal.SIGKILL)
        pytest.fail("the child kept running after the recorder gave up")


def test_check_without_the_binary_explains_how_to_build_it(tmp_path: Path):
    with pytest.raises(CaptureNotInstalled, match="capture/install.sh"):
        CaptureRecorder(tmp_path / "nope").check()


@pytest.mark.parametrize("status", [0, 3, -signal.SIGKILL])
@pytest.mark.parametrize("ignore_stop", [False, True])
def test_wrapper_exit_still_stops_its_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int, ignore_stop: bool
):
    binary = wrapper(tmp_path, exit_status=status, ignore_stop=ignore_stop)
    monkeypatch.setattr("meeting_notes.recorder.STOP_TIMEOUT_SECONDS", 0.2)
    try:
        if status or ignore_stop:
            with pytest.raises(CaptureError):
                CaptureRecorder(binary).record(tmp_path, threading.Event())
        else:
            CaptureRecorder(binary).record(tmp_path, threading.Event())
        assert_gone(int((tmp_path / "child.pid").read_text()))
        assert_gone(int((tmp_path / "wrapper.pid").read_text()))
        assert (tmp_path / "finished").exists() is not ignore_stop
    finally:
        kill_child(tmp_path)


def test_wrapper_exit_does_not_shorten_the_childs_grace_period(tmp_path: Path):
    binary = wrapper(tmp_path, exit_status=0, finish_delay=0.2)
    try:
        CaptureRecorder(binary).record(tmp_path, threading.Event())
        assert (tmp_path / "finished").exists()
        assert_gone(int((tmp_path / "child.pid").read_text()))
    finally:
        kill_child(tmp_path)


def test_capture_owns_a_fresh_session_and_pins_its_group_until_shutdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    binary = wrapper(tmp_path, exit_status=0)
    capture = CaptureProcess([str(binary)])
    signals: list[signal.Signals] = []
    killpg = os.killpg
    try:
        assert stop_when_ready(tmp_path / "child.pid").wait(10)
        child = int((tmp_path / "child.pid").read_text())
        assert os.getpgid(child) == capture.process.pid
        assert os.getsid(child) == capture.process.pid
        assert os.getpgid(os.getpid()) != capture.process.pid
        wait_for_exit(capture)

        def signal_owned_group(group: int, sig: signal.Signals) -> None:
            assert group == capture.process.pid
            # The exited wrapper is still ours to reap when any signal is sent.
            assert os.waitid(os.P_PID, group, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
            signals.append(sig)
            killpg(group, sig)

        monkeypatch.setattr(recorder.os, "killpg", signal_owned_group)
        capture.stop()
        assert signals == [signal.SIGINT]
        assert capture.process.returncode == 0
        assert_gone(child)
    finally:
        kill_child(tmp_path)
        capture.process.wait(timeout=5)


def test_unconfirmed_shutdown_is_distinct_from_salvageable_capture_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    binary = wrapper(tmp_path, exit_status=0, ignore_stop=True)
    monkeypatch.setattr(recorder, "STOP_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(recorder, "KILL_TIMEOUT_SECONDS", 0.05)
    signals: list[signal.Signals] = []

    def signal_without_exit(group: int, sig: signal.Signals) -> None:
        assert group == int((tmp_path / "wrapper.pid").read_text())
        signals.append(sig)

    monkeypatch.setattr(recorder.os, "killpg", signal_without_exit)
    try:
        with pytest.raises(CaptureStillRunning, match="still running"):
            CaptureRecorder(binary).record(tmp_path, threading.Event())
        assert signals == [signal.SIGINT, signal.SIGKILL]
        assert_gone(int((tmp_path / "wrapper.pid").read_text()))
        os.kill(int((tmp_path / "child.pid").read_text()), 0)
    finally:
        kill_child(tmp_path)


@pytest.mark.parametrize("failure", ["ps_status", "ps_invalid", "ps_timeout", "wait"])
def test_observation_errors_fail_closed_without_signalling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
):
    binary = wrapper(tmp_path, exit_status=0, ignore_stop=True)
    capture = CaptureProcess([str(binary)])
    try:
        assert stop_when_ready(tmp_path / "child.pid").wait(10)
        wait_for_exit(capture)

        def bad_ps(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            if failure == "ps_timeout":
                raise subprocess.TimeoutExpired(args, 1)
            return subprocess.CompletedProcess(args, int(failure == "ps_status"), "invalid")

        def bad_wait(*args: object) -> None:
            raise ChildProcessError("cannot observe child")

        def unexpected_signal(*args: object) -> None:
            pytest.fail("observation failure must not signal an unverified group")

        monkeypatch.setattr(recorder.subprocess, "run", bad_ps)
        monkeypatch.setattr(recorder.os, "killpg", unexpected_signal)
        if failure == "wait":
            monkeypatch.setattr(recorder.os, "waitid", bad_wait)
        with pytest.raises(CaptureStillRunning):
            capture.stop()
        assert capture.process.returncode == 0
    finally:
        kill_child(tmp_path)
        capture.process.wait(timeout=5)


def test_defunct_group_members_do_not_delay_shutdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    binary = tmp_path / "notes-capture"
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)
    capture = CaptureProcess([str(binary)])
    wait_for_exit(capture)

    def defunct_group(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0, f"{capture.process.pid} Z\n{os.getpgrp()} S\n")

    def unexpected_signal(*args: object) -> None:
        pytest.fail("defunct processes cannot record")

    monkeypatch.setattr(recorder.subprocess, "run", defunct_group)
    monkeypatch.setattr(recorder.os, "killpg", unexpected_signal)
    capture.stop()
    assert capture.process.returncode == 0
    assert not capture.forced


@pytest.mark.parametrize("error", [KeyboardInterrupt(), SystemExit(7), RuntimeError("interrupted")])
@pytest.mark.parametrize("shutdown_fails", [False, True])
def test_cleanup_preserves_interrupts_and_exits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException, shutdown_fails: bool
):
    binary = wrapper(tmp_path, exit_status=0)
    monkeypatch.setattr(recorder, "STOP_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(recorder, "KILL_TIMEOUT_SECONDS", 0.05)

    class InterruptedStop(threading.Event):
        def wait(self, timeout: float | None = None) -> bool:
            assert stop_when_ready(tmp_path / "child.pid").wait(10)
            raise error

    def cannot_signal(*args: object) -> None:
        raise PermissionError("signal denied")

    if shutdown_fails:
        monkeypatch.setattr(recorder.os, "killpg", cannot_signal)
    expected = (
        CaptureStillRunning if shutdown_fails and isinstance(error, RuntimeError) else type(error)
    )
    try:
        with pytest.raises(expected) as caught:
            CaptureRecorder(binary).record(tmp_path, InterruptedStop())
        if expected is type(error):
            assert caught.value is error
            if shutdown_fails:
                assert "Capture cleanup failed" in " ".join(error.__notes__)
        if not shutdown_fails:
            assert_gone(int((tmp_path / "child.pid").read_text()))
    finally:
        kill_child(tmp_path)
