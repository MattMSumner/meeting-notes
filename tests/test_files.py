from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier
from typing import Any, TextIO, cast

import pytest

from meeting_notes import files


def test_publishes_complete_utf8_text(tmp_path: Path):
    path = tmp_path / "saved.json"
    path.write_text("old")

    files.atomic_write_text(path, "new café\n")

    assert path.read_bytes() == "new café\n".encode()
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("stage", ["write", "close"])
@pytest.mark.parametrize("failure", [OSError("disk full"), KeyboardInterrupt()])
def test_failed_write_or_close_preserves_original_and_cleans_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stage: str, failure: BaseException
):
    path = tmp_path / "saved.json"
    path.write_text("original")
    temporary_file = files.NamedTemporaryFile

    @contextmanager
    def failing_file(**kwargs: Any) -> Generator[TextIO]:
        with cast(TextIO, temporary_file(**kwargs)) as stream:
            write = stream.write

            def partial_write(text: str) -> int:
                write(text[:3])
                raise failure

            if stage == "write":
                monkeypatch.setattr(stream, "write", partial_write)
            yield stream
        if stage == "close":
            raise failure

    monkeypatch.setattr(files, "NamedTemporaryFile", failing_file)

    with pytest.raises(type(failure)):
        files.atomic_write_text(path, "replacement")

    assert path.read_text() == "original"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("exists", [False, True])
def test_failed_replacement_cleans_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exists: bool
):
    path = tmp_path / "saved.json"
    if exists:
        path.write_text("original")

    def fail_replace(source: Path, destination: Path) -> None:
        assert source.parent == destination.parent
        assert source.read_text() == "replacement"
        raise OSError("replace failed")

    monkeypatch.setattr(files.os, "replace", fail_replace)

    with pytest.raises(OSError, match="replace failed"):
        files.atomic_write_text(path, "replacement")

    assert path.read_text() == "original" if exists else not path.exists()
    assert list(tmp_path.glob("*.tmp")) == []


def test_concurrent_writes_use_distinct_complete_staging_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = tmp_path / "saved.json"
    path.write_text("original")
    contents = ["a" * 100_000, "b" * 100_000]
    staged: list[Path] = []
    ready = Barrier(2)
    replace = files.os.replace

    def replace_together(source: Path, destination: Path) -> None:
        assert source.parent == destination.parent
        assert source.read_text() in contents
        assert destination.read_text() == "original"
        staged.append(source)
        ready.wait(timeout=5)
        replace(source, destination)

    monkeypatch.setattr(files.os, "replace", replace_together)

    def publish(text: str) -> None:
        files.atomic_write_text(path, text)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(publish, contents))

    assert len(set(staged)) == 2
    assert path.read_text() in contents
    assert list(tmp_path.iterdir()) == [path]
