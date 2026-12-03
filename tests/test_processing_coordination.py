"""Per-meeting writer exclusion and retryable capture-to-processing handoff."""

import os
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

import pytest
from test_cli import FakeRecorder, FakeSummarizer, FakeTranscriber, write_capture
from test_start_stop import (
    FakeCalendar,
    FakeDesktop,
    FakeProcesses,
    meeting,
    orphaned,
    recording_by,
)

from meeting_notes import cli, pipeline, session
from meeting_notes.config import Config
from meeting_notes.session import Phase, Session
from meeting_notes.store import MeetingDir, MeetingStore
from meeting_notes.transcript import Segment


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(data_dir=tmp_path / "data", notes_dir=tmp_path / "vault", model="x")


def run(
    config: Config,
    processes: FakeProcesses,
    *args: str,
    transcriber: FakeTranscriber | None = None,
    desktop: FakeDesktop | None = None,
) -> int:
    return cli.main(
        list(args),
        config=config,
        processes=processes,
        desktop=desktop or FakeDesktop(),
        calendar=FakeCalendar(),
        make_recorder=lambda _: FakeRecorder(),
        make_transcriber=lambda _: transcriber or FakeTranscriber(),
        make_summarizer=lambda _: FakeSummarizer(),
    )


def test_operation_lock_excludes_an_independent_process_and_survives_owner_death(config: Config):
    directory, other = meeting(config), meeting(config, "Other")
    script = """
import sys
from pathlib import Path
from meeting_notes import session
from meeting_notes.store import MeetingDir
with session.operation_lock(MeetingDir(Path(sys.argv[1]))) as acquired:
    print(acquired, flush=True)
    sys.stdin.read()
"""
    with subprocess.Popen(
        [sys.executable, "-c", script, str(directory.path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as owner:
        try:
            assert owner.stdout is not None and owner.stdout.readline().strip() == "True"
            with session.operation_lock(directory) as acquired:
                assert not acquired
            # An orphan marker does not authorize bypassing the operation lock.
            orphaned(directory, Phase.PENDING)
            before = session.read(directory)
            processes = FakeProcesses()
            for command in ("transcribe", "summarize", "render"):
                assert run(config, processes, command, directory.id) == 1
            assert run(config, processes, "stop") == 1
            assert session.read(directory) == before
            assert not processes.spawned and not processes.stopped_captures
            with session.operation_lock(other) as acquired:
                assert acquired
            with session.lock(MeetingStore(config.data_dir)):
                pass
        finally:
            owner.kill()
            owner.wait(timeout=5)
    with session.operation_lock(directory) as acquired:
        assert acquired
    # Closing a descriptor must not replace the inode another claimant uses.
    with session.operation_lock(directory) as first:
        with session.operation_lock(directory) as second:
            assert first and not second


@pytest.mark.parametrize("command", ["transcribe", "summarize", "render"])
@pytest.mark.parametrize("phase", [Phase.RECORDING, Phase.STOPPING])
@pytest.mark.parametrize("owner", ["live", "dead", "reused", "corrupt"])
def test_stage_commands_refuse_unfinished_capture(
    config: Config, command: str, phase: Phase, owner: str
):
    directory = meeting(config)
    processes = FakeProcesses()
    recording_by(processes, directory)
    current = session.read(directory)
    assert current is not None
    session.write(
        directory, Session(current.pid, current.process_started, phase, current.started_at)
    )
    if owner == "dead":
        processes.running.pop(current.pid)
    elif owner == "reused":
        processes.running[current.pid] = "different process"
    elif owner == "corrupt":
        session.session_file(directory).write_text('{"pid":')
    before = session.read(directory)
    transcriber = FakeTranscriber()
    assert run(config, processes, command, directory.id, transcriber=transcriber) == 1
    assert session.read(directory) == before
    assert not transcriber.calls
    assert not config.notes_dir.exists()


@pytest.mark.parametrize("failure", [OSError, KeyboardInterrupt])
@pytest.mark.parametrize("retry", ["stop", "transcribe"])
def test_failed_spawn_retains_nonrecording_handoff_until_retry(
    config: Config, failure: type[BaseException], retry: str, capsys: pytest.CaptureFixture[str]
):
    class FailingSpawn(FakeProcesses):
        attempts = 0

        def spawn(self, args: list[str], log: Path) -> int:
            self.attempts += 1
            if self.attempts == 1:
                raise failure("synthetic launch failure")
            return super().spawn(args, log)

    processes = FailingSpawn()
    directory = meeting(config)
    write_capture(directory.path)
    orphaned(directory)
    if failure is OSError:
        assert run(config, processes, "stop") == 1
    else:
        with pytest.raises(KeyboardInterrupt):
            run(config, processes, "stop")
    current = session.read(directory)
    assert current is not None and current.phase == Phase.PENDING
    assert not session.is_running(current, processes)
    assert processes.stopped_captures == [directory.path]
    assert run(config, processes, "status") == 0
    output = capsys.readouterr()
    assert "transcription is pending" in output.out
    assert f"notes transcribe {directory.id}" in output.out
    assert "Nothing is recording" not in output.out + output.err
    transcriber = FakeTranscriber({"me": [Segment(0, 1, "Synthetic speech.")]})
    if retry == "stop":
        assert run(config, processes, "stop") == 0
        assert processes.spawned[0] == ["transcribe", directory.id, "--background"]
    else:
        assert run(config, processes, "transcribe", directory.id, transcriber=transcriber) == 0
        assert len(transcriber.calls) == 2
        assert pipeline.conversation(directory).lines
        assert session.read(directory) is None
    assert processes.stopped_captures == [directory.path]


def test_failed_pending_handoff_does_not_prevent_another_recording(config: Config):
    class FailingTranscription(FakeProcesses):
        def spawn(self, args: list[str], log: Path) -> int:
            if args[0] == "transcribe":
                raise OSError("synthetic launch failure")
            return super().spawn(args, log)

    directory = meeting(config)
    write_capture(directory.path)
    orphaned(directory, Phase.PENDING)
    processes = FailingTranscription()
    assert run(config, processes, "start", "--title", "Next") == 0
    current = session.read(directory)
    assert current is not None and current.phase == Phase.PENDING
    assert processes.spawned[0][0] == "record"
    assert processes.stopped_captures == []


def test_live_stop_signals_the_owner_while_its_operation_lock_is_held(config: Config):
    directory = meeting(config)
    processes = FakeProcesses()
    recording_by(processes, directory)

    def stop(pid: int) -> None:
        assert session.stop_request_file(directory).is_file()
        with session.operation_lock(directory) as acquired:
            assert not acquired
        current = session.read(directory)
        assert current is not None
        session.write(
            directory, Session(pid, current.process_started, Phase.PROCESSING, current.started_at)
        )

    processes.on_interrupt = stop
    with session.operation_lock(directory) as acquired:
        assert acquired
        assert run(config, processes, "stop") == 0
    assert processes.interrupted == [4000]


@pytest.mark.parametrize("command", ["transcribe", "summarize", "render"])
def test_processing_reservation_protects_child_startup(config: Config, command: str):
    directory = meeting(config)
    processes = FakeProcesses()
    processes.running[4000] = "child"
    session.write(
        directory, Session(4000, "child", Phase.PROCESSING, directory.load_meeting().started_at)
    )
    before = session.read(directory)
    assert run(config, processes, command, directory.id) == 1
    assert session.read(directory) == before


@pytest.mark.parametrize("command", ["summarize", "render"])
def test_pending_handoff_requires_transcription(config: Config, command: str):
    directory = meeting(config)
    orphaned(directory, Phase.PENDING)
    before = session.read(directory)
    assert run(config, FakeProcesses(), command, directory.id) == 1
    assert session.read(directory) == before


@pytest.mark.parametrize("failure", [RuntimeError, KeyboardInterrupt])
def test_processing_releases_session_and_operation_claim_on_failure(
    config: Config, failure: type[BaseException]
):
    directory = meeting(config)
    write_capture(directory.path)

    class Broken(FakeTranscriber):
        def transcribe(self, audio: Path) -> list[Segment]:
            raise failure("synthetic processing interruption")

    with pytest.raises(failure):
        run(config, FakeProcesses(), "transcribe", directory.id, transcriber=Broken())
    assert session.read(directory) is None
    with session.operation_lock(directory) as acquired:
        assert acquired
    transcriber = FakeTranscriber()
    assert run(config, FakeProcesses(), "transcribe", directory.id, transcriber=transcriber) == 0
    assert len(transcriber.calls) == 2


def test_processing_excludes_competing_stages_without_blocking_other_meetings(config: Config):
    directory, other = meeting(config), meeting(config, "Other")
    write_capture(directory.path)
    write_capture(other.path)
    entered, release = threading.Event(), threading.Event()
    results: list[int] = []
    failures: list[BaseException] = []
    processes = FakeProcesses()

    class Paused(FakeTranscriber):
        def transcribe(self, audio: Path) -> list[Segment]:
            entered.set()
            assert release.wait(5)
            return [Segment(0, 1, "Synthetic speech.")]

    def write() -> None:
        try:
            results.append(run(config, processes, "transcribe", directory.id, transcriber=Paused()))
        except BaseException as error:
            failures.append(error)

    writer = threading.Thread(target=write, daemon=True)
    writer.start()
    try:
        assert entered.wait(5), failures
        before = session.read(directory)
        for command in ("transcribe", "summarize", "render"):
            assert run(config, processes, command, directory.id) == 1
        assert session.read(directory) == before
        transcriber = FakeTranscriber({"me": [Segment(0, 1, "Other speech.")]})
        assert run(config, processes, "transcribe", other.id, transcriber=transcriber) == 0
        assert len(transcriber.calls) == 2
        assert run(config, processes, "start", "--title", "Next") == 0
        assert processes.spawned[-1][0] == "record"
    finally:
        release.set()
        writer.join(5)
    assert not writer.is_alive() and failures == [] and results == [0]
    assert session.read(directory) is None


def test_immediate_child_sees_published_session_and_released_operation_lock(
    config: Config, monkeypatch: pytest.MonkeyPatch
):
    directory = meeting(config)
    write_capture(directory.path)
    orphaned(directory)
    child_waiting, spawned, child_done = threading.Event(), threading.Event(), threading.Event()
    results: list[int] = []
    failures: list[BaseException] = []
    seen: list[Session | None] = []
    parent_pid = os.getpid()
    child_pid = 5001
    child: threading.Thread | None = None
    original_lock, original_read = session.lock, session.read

    def is_child() -> bool:
        return threading.current_thread().name == "immediate-child"

    monkeypatch.setattr(os, "getpid", lambda: child_pid if is_child() else parent_pid)

    @contextmanager
    def lock(store: MeetingStore):
        if is_child():
            child_waiting.set()
        with original_lock(store):
            yield
        if not is_child() and spawned.is_set():
            # Force the child to finish before the parent can leave its spawn gate.
            assert child_done.wait(5), failures

    def read(meeting_dir: MeetingDir) -> Session | None:
        current = original_read(meeting_dir)
        if is_child():
            seen.append(current)
        return current

    def work() -> None:
        try:
            transcriber = FakeTranscriber({"me": [Segment(0, 1, "Synthetic speech.")]})
            results.append(
                run(
                    config,
                    processes,
                    "transcribe",
                    directory.id,
                    "--background",
                    transcriber=transcriber,
                )
            )
        except BaseException as error:
            failures.append(error)
        finally:
            child_done.set()

    class Immediate(FakeProcesses):
        def spawn(self, args: list[str], log: Path) -> int:
            nonlocal child
            pid = super().spawn(args, log)
            assert pid == child_pid
            child = threading.Thread(target=work, name="immediate-child", daemon=True)
            child.start()
            assert child_waiting.wait(5)
            spawned.set()
            return pid

    processes = Immediate()
    monkeypatch.setattr(session, "lock", lock)
    monkeypatch.setattr(session, "read", read)
    try:
        assert run(config, processes, "stop") == 0
    finally:
        if child is not None:
            child.join(5)
    assert failures == [] and results == [0]
    assert seen and seen[0] is not None
    assert seen[0].pid == child_pid and seen[0].phase == Phase.PROCESSING
    assert session.read(directory) is None
