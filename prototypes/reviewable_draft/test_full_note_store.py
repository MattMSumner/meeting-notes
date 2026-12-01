# pyright: reportPrivateUsage=false

import errno
import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from . import full_note as full
from . import full_note_store as archive
from . import work_review as review
from .test_full_note import note, snapshot


def inventory(path: Path) -> dict[str, bytes]:
    return {
        str(file.relative_to(path)): file.read_bytes() for file in path.rglob("*") if file.is_file()
    }


def test_save_load_manifest_baseline_and_exact_generation_result(tmp_path: Path) -> None:
    store = archive.Store(tmp_path)
    original = note()
    saved = store.save(original)
    loaded = store.load(original.generation_id)
    assert loaded.saved == saved
    assert loaded.note == original and not loaded.markdown_changed
    assert loaded.markdown_bytes == full.render(original).encode()
    assert loaded.markdown == full.render(original)
    assert store.list_generations() == (saved,)
    manifest = json.loads((saved.path / "manifest.json").read_bytes())
    assert manifest["version"] == 1 and manifest["editable"] == "note.md"
    for filename, digest in manifest["files"].items():
        assert archive._hash((saved.path / filename).read_bytes()) == digest
    assert (tmp_path / archive._LOCK).is_file()


@pytest.mark.parametrize(
    "edited", [b"Owner edit.\r\n\tKeep bytes.\r\n", b"", "Owner: café\n".encode()]
)
def test_new_incomplete_generation_and_duplicates_preserve_edited_previous_note(
    tmp_path: Path, edited: bytes
) -> None:
    store = archive.Store(tmp_path)
    first = note("complete")
    saved = store.save(first)
    (saved.path / "note.md").write_bytes(edited)
    previous = inventory(saved.path)
    newer = note("incomplete")
    failed = review.host_unavailable(review.prepare(newer.snapshot, newer.generation_id))
    newer = full.assemble(
        newer.snapshot, newer.generation_id, newer.summary, newer.decisions, failed
    )
    next_saved = store.save(newer)
    assert inventory(saved.path) == previous
    inspected = store.load(first.generation_id)
    assert inspected.markdown_bytes == edited and inspected.markdown == edited.decode()
    assert inspected.markdown_changed and inspected.note == first
    assert store.load(newer.generation_id).note.incomplete
    assert {row.path for row in store.list_generations()} == {saved.path, next_saved.path}
    before = inventory(tmp_path)
    for attempted in (
        first,
        note(first.generation_id, replace(first.snapshot, title="Different input")),
    ):
        with pytest.raises(FileExistsError):
            store.save(attempted)
        assert inventory(tmp_path) == before


def test_identical_generation_never_overwrites_even_unedited_bytes(tmp_path: Path) -> None:
    store = archive.Store(tmp_path)
    store.save(note())
    before = inventory(tmp_path)
    with pytest.raises(FileExistsError):
        store.save(note())
    assert inventory(tmp_path) == before


def test_explicit_empty_writing_survives_but_missing_writing_fails(tmp_path: Path) -> None:
    store = archive.Store(tmp_path)
    original = note(saved=snapshot(""))
    saved = store.save(original)
    assert store.load(original.generation_id).note.snapshot.handwritten_text == ""
    value = json.loads((saved.path / "snapshot.json").read_bytes())
    del value["handwritten_text"]
    (saved.path / "snapshot.json").write_text(json.dumps(value))
    with pytest.raises(ValueError):
        store.load(original.generation_id)


@pytest.mark.parametrize(
    "mode", ["traversal", "symlink", "ancestor_symlink", "file", "fifo", "missing"]
)
def test_storage_root_requires_ordinary_existing_parents(tmp_path: Path, mode: str) -> None:
    root = tmp_path / "storage"
    if mode == "traversal":
        root = tmp_path / ".." / tmp_path.name
    elif mode in ("symlink", "ancestor_symlink"):
        target = tmp_path / "target"
        target.mkdir()
        root.symlink_to(target)
        if mode == "ancestor_symlink":
            (target / "child").mkdir()
            root = root / "child"
    elif mode == "file":
        root.write_text("Owner file")
    elif mode == "fifo":
        os.mkfifo(root)
    with pytest.raises((ValueError, OSError)):
        archive.Store(root)


@pytest.mark.parametrize("generation", ["../escape", "safe/../../escape"])
def test_generation_parent_traversal_is_rejected(tmp_path: Path, generation: str) -> None:
    with pytest.raises(ValueError):
        archive.Store(tmp_path).save(note(generation))
    assert not tuple(tmp_path.iterdir())


def test_slash_containing_host_identity_is_hashed_without_nested_paths(tmp_path: Path) -> None:
    store = archive.Store(tmp_path)
    original = note("authored/host/generation")
    saved = store.save(original)
    assert saved.path.parent == tmp_path
    assert archive._COMMITTED.fullmatch(saved.path.name)
    assert store.load(original.generation_id).note == original


@pytest.mark.parametrize("mode", ["symlink", "dangling", "directory", "fifo", "hardlink"])
def test_lock_rejects_symlinks_and_nonordinary_files_without_deleting_them(
    tmp_path: Path, mode: str
) -> None:
    store = archive.Store(tmp_path)
    lock = tmp_path / archive._LOCK
    target = tmp_path / "owner-work"
    if mode in ("symlink", "hardlink"):
        target.write_text("Retain owner work")
    if mode in ("symlink", "dangling"):
        lock.symlink_to(target)
    elif mode == "directory":
        lock.mkdir()
    elif mode == "fifo":
        os.mkfifo(lock)
    else:
        os.link(target, lock)
    with pytest.raises((ValueError, OSError)):
        store.save(note())
    assert lock.exists() or lock.is_symlink()
    if target.exists():
        assert target.read_text() == "Retain owner work"


@pytest.mark.parametrize("mode", ["symlink", "directory", "fifo", "file"])
def test_nonordinary_or_existing_final_is_never_overwritten(tmp_path: Path, mode: str) -> None:
    store = archive.Store(tmp_path)
    final = tmp_path / archive._name(note().generation_id)
    if mode == "symlink":
        final.symlink_to(tmp_path / "missing")
    elif mode == "directory":
        final.mkdir()
    elif mode == "fifo":
        os.mkfifo(final)
    else:
        final.write_text("Owner work")
    with pytest.raises(FileExistsError):
        store.save(note())
    for read in (lambda: store.load(note().generation_id), store.list_generations):
        with pytest.raises((OSError, ValueError)):
            read()
    assert final.exists() or final.is_symlink()


@pytest.mark.parametrize(
    "filename", ["snapshot.json", "full-note.json", "generated.md", "manifest.json"]
)
@pytest.mark.parametrize("mode", ["missing", "changed", "symlink", "fifo", "hardlink"])
def test_corrupt_immutable_inputs_or_manifest_fail_load_and_listing_closed(
    tmp_path: Path, filename: str, mode: str
) -> None:
    store = archive.Store(tmp_path)
    saved = store.save(note())
    target = saved.path / filename
    owner = tmp_path / "owner-work"
    owner.write_text("Retain this")
    target.unlink()
    if mode == "changed":
        target.write_text("{}\n")
    elif mode == "symlink":
        target.symlink_to(owner)
    elif mode == "fifo":
        os.mkfifo(target)
    elif mode == "hardlink":
        os.link(owner, target)
    for read in (lambda: store.load(note().generation_id), store.list_generations):
        with pytest.raises((OSError, ValueError)):
            read()
    assert owner.read_text() == "Retain this"


def test_manifest_cannot_rebaseline_edited_markdown(tmp_path: Path) -> None:
    store = archive.Store(tmp_path)
    saved = store.save(note())
    (saved.path / "note.md").write_bytes(b"Owner edit\r\n")
    manifest = json.loads((saved.path / "manifest.json").read_bytes())
    manifest["files"]["note.md"] = archive._hash(b"Owner edit\r\n")
    (saved.path / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="manifest"):
        store.load(note().generation_id)
    assert (saved.path / "note.md").read_bytes() == b"Owner edit\r\n"


def test_mixed_generation_payloads_and_wrong_directory_fail(tmp_path: Path) -> None:
    store = archive.Store(tmp_path)
    first = store.save(note("first"))
    second = store.save(note("second"))
    (second.path / "full-note.json").write_bytes((first.path / "full-note.json").read_bytes())
    with pytest.raises(ValueError):
        store.load("second")
    first.path.rename(tmp_path / archive._name("another"))
    with pytest.raises(ValueError):
        store.load("another")


def test_edited_markdown_requires_strict_utf8_and_no_newline_translation(tmp_path: Path) -> None:
    store = archive.Store(tmp_path)
    saved = store.save(note())
    path = saved.path / "note.md"
    path.write_bytes(b"one\r\ntwo\r\n")
    assert store.load(note().generation_id).markdown == "one\r\ntwo\r\n"
    path.write_bytes(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        store.load(note().generation_id)
    assert path.read_bytes() == b"\xff"


@pytest.mark.parametrize("same_generation", [True, False])
def test_two_actual_processes_use_independent_lock_descriptors(
    tmp_path: Path, same_generation: bool
) -> None:
    store = archive.Store(tmp_path)
    old = store.save(note("old"))
    (old.path / "note.md").write_bytes(b"Owner edit\r\n")
    before = inventory(old.path)
    script = """
import sys
from pathlib import Path
from prototypes.reviewable_draft.full_note_store import Store
from prototypes.reviewable_draft.test_full_note import note
print('READY', flush=True)
try:
    Store(Path(sys.argv[1])).save(note(sys.argv[2]))
except FileExistsError:
    print('DUPLICATE')
else:
    print('SAVED')
"""
    children: list[subprocess.Popen[str]] = []
    with archive._locked(tmp_path):
        for generation in ("race", "race" if same_generation else "other"):
            child = subprocess.Popen(
                [sys.executable, "-c", script, str(tmp_path), generation],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            children.append(child)
            assert child.stdout is not None
            assert child.stdout.readline() == "READY\n"
        assert all(child.poll() is None for child in children)
    outcomes: list[str] = []
    try:
        for child in children:
            out, err = child.communicate(timeout=30)
            assert child.returncode == 0, err
            outcomes.append(out.strip())
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.communicate()
    assert sorted(outcomes) == (["DUPLICATE", "SAVED"] if same_generation else ["SAVED", "SAVED"])
    assert len(store.list_generations()) == (2 if same_generation else 3)
    assert inventory(old.path) == before


@pytest.mark.parametrize(
    "phase",
    [
        "before_claim",
        "during_claim",
        "during_write",
        "reload",
        "publication",
        "after_commit",
        "after_commit_fsync",
    ],
)
@pytest.mark.parametrize("interrupt", [False, True])
def test_failure_and_interrupt_preserve_prior_generations_and_crash_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str, interrupt: bool
) -> None:
    store = archive.Store(tmp_path)
    prior = store.save(note("prior"))
    (prior.path / "note.md").write_bytes(b"Owner edited prior.\r\n")
    before = inventory(prior.path)
    original_write, original_inspect, original_publish = (
        archive._write,
        archive._inspect,
        archive._publish,
    )
    original_fsync = os.fsync
    error: type[BaseException] = KeyboardInterrupt if interrupt else OSError
    committed = False

    def write(parent: int, name: str, data: bytes) -> None:
        if phase == "before_claim" and name.startswith(".claim-"):
            raise error("injected before claim")
        if (phase == "during_claim" and name.startswith(".claim-")) or (
            phase == "during_write" and name == "full-note.json"
        ):
            original_write(parent, name, data[:7])
            raise error("injected partial write")
        original_write(parent, name, data)

    def inspect(parent: int, name: str, root: Path) -> archive.Inspection:
        if phase == "reload" and name.startswith(".staged-"):
            raise error("injected reload failure")
        return original_inspect(parent, name, root)

    def publish(parent: int, stage: str, final: str) -> None:
        nonlocal committed
        if phase == "publication":
            raise error("injected rename failure")
        original_publish(parent, stage, final)
        committed = True
        if phase == "after_commit":
            raise error("injected immediately after publication")

    def fsync(fd: int) -> None:
        if phase == "after_commit_fsync" and committed:
            raise error("injected post-publication fsync failure")
        original_fsync(fd)

    with monkeypatch.context() as patch:
        patch.setattr(archive, "_write", write)
        patch.setattr(archive, "_inspect", inspect)
        patch.setattr(archive, "_publish", publish)
        patch.setattr(os, "fsync", fsync)
        with pytest.raises(error):
            store.save(note("new"))
    assert inventory(prior.path) == before
    assert store.load("prior").markdown_bytes == b"Owner edited prior.\r\n"
    listed = store.list_generations()
    assert {item.generation_id for item in listed} == ({"prior", "new"} if committed else {"prior"})
    evidence = inventory(tmp_path)
    if phase != "before_claim":
        with pytest.raises(FileExistsError):
            store.save(note("new"))
        assert inventory(tmp_path) == evidence
    else:
        store.save(note("new"))
    assert (tmp_path / archive._LOCK).is_file()
    if phase in ("during_write", "reload", "publication"):
        assert any(path.name.startswith(".staged-") for path in tmp_path.iterdir())


def test_exclusive_publish_refuses_even_an_existing_empty_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = archive.Store(tmp_path)
    original = archive._publish

    def race(parent: int, stage: str, final: str) -> None:
        os.mkdir(final, dir_fd=parent)
        original(parent, stage, final)

    monkeypatch.setattr(archive, "_publish", race)
    with pytest.raises(FileExistsError):
        store.save(note())
    final = tmp_path / archive._name(note().generation_id)
    assert final.is_dir() and not tuple(final.iterdir())
    assert any(path.name.startswith(".staged-") for path in tmp_path.iterdir())
    with pytest.raises(ValueError):
        store.list_generations()


@pytest.mark.parametrize("mode", ["symlink", "directory", "fifo"])
def test_preexisting_staging_path_is_retained_and_never_resumed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    class Fixed:
        hex = "fixed"

    store = archive.Store(tmp_path)
    stage = tmp_path / ".staged-fixed"
    if mode == "symlink":
        stage.symlink_to(tmp_path / "missing")
    elif mode == "directory":
        stage.mkdir()
        (stage / "owner-work").write_text("retain")
    else:
        os.mkfifo(stage)
    monkeypatch.setattr(archive.uuid, "uuid4", Fixed)
    with pytest.raises(FileExistsError):
        store.save(note())
    assert store.list_generations() == ()
    assert stage.exists() or stage.is_symlink()
    if mode == "directory":
        assert (stage / "owner-work").read_text() == "retain"


def test_reload_rechecks_render_and_catches_storage_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = archive.Store(tmp_path)
    original = archive._write

    def corrupt(parent: int, name: str, data: bytes) -> None:
        original(parent, name, b"wrong\n" if name == "generated.md" else data)

    monkeypatch.setattr(archive, "_write", corrupt)
    with pytest.raises(ValueError):
        store.save(note())
    assert store.list_generations() == ()


def test_unreadable_snapshot_and_midread_edits_fail_without_changing_user_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = archive.Store(tmp_path)
    saved = store.save(note())
    original = archive._read

    def unreadable(parent: int, name: str) -> bytes:
        if name == "snapshot.json":
            raise PermissionError("injected unreadable snapshot")
        return original(parent, name)

    with monkeypatch.context() as patch:
        patch.setattr(archive, "_read", unreadable)
        with pytest.raises(PermissionError):
            store.load(note().generation_id)

    def edited(parent: int, name: str) -> bytes:
        data = original(parent, name)
        if name == "snapshot.json":
            (saved.path / "note.md").write_bytes(b"Concurrent owner edit\r\n")
        return data

    with monkeypatch.context() as patch:
        patch.setattr(archive, "_read", edited)
        with pytest.raises(ValueError, match="changed during inspection"):
            store.load(note().generation_id)
    assert (saved.path / "note.md").read_bytes() == b"Concurrent owner edit\r\n"


def test_root_replacement_after_store_construction_is_guarded(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    store = archive.Store(root)
    root.rmdir()
    root.symlink_to(tmp_path)
    with pytest.raises(OSError):
        store.save(note())


def test_manifest_unknown_duplicate_nonfinite_and_wrong_types_fail(tmp_path: Path) -> None:
    store = archive.Store(tmp_path)
    saved = store.save(note())
    path = saved.path / "manifest.json"
    content = path.read_text()
    value: Any = json.loads(content)
    value["unknown"] = "extra"
    for changed in (
        json.dumps(value),
        content.replace('"version": 1', '"version": true'),
        content.replace('"version": 1', '"version": NaN'),
        content.replace('"version": 1', '"version": 1, "version": 1'),
    ):
        path.write_text(changed)
        with pytest.raises(ValueError):
            store.load(note().generation_id)


def test_old_access_times_do_not_make_ordinary_inspection_fail(tmp_path: Path) -> None:
    store = archive.Store(tmp_path)
    saved = store.save(note())
    for path in saved.path.iterdir():
        os.utime(path, ns=(0, path.stat().st_mtime_ns))
    assert store.load(note().generation_id).note == note()


def test_unsupported_exclusive_rename_fails_closed_and_retains_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = archive.Store(tmp_path)

    def unsupported(*args: object, **kwargs: object) -> object:
        return object()

    monkeypatch.setattr(archive.ctypes, "CDLL", unsupported)
    with pytest.raises(OSError) as caught:
        store.save(note())
    assert caught.value.errno == errno.ENOTSUP
    assert store.list_generations() == ()
    assert any(path.name.startswith(".staged-") for path in tmp_path.iterdir())
    with pytest.raises(FileExistsError):
        store.save(note())


def test_actual_process_crash_releases_lock_and_retains_uncommitted_evidence(
    tmp_path: Path,
) -> None:
    store = archive.Store(tmp_path)
    previous = store.save(note("previous"))
    (previous.path / "note.md").write_bytes(b"Owner edit\r\n")
    before = inventory(previous.path)
    script = """
import os, sys
from pathlib import Path
from prototypes.reviewable_draft import full_note_store as archive
from prototypes.reviewable_draft.test_full_note import note
original = archive._write
def crash(parent, name, data):
    original(parent, name, data[:7] if name == 'full-note.json' else data)
    if name == 'full-note.json':
        os._exit(23)
archive._write = crash
archive.Store(Path(sys.argv[1])).save(note('crashed'))
"""
    child = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        capture_output=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        timeout=30,
    )
    assert child.returncode == 23
    assert store.list_generations() == (previous,)
    assert inventory(previous.path) == before
    with pytest.raises(FileNotFoundError):
        store.load("crashed")
    evidence = inventory(tmp_path)
    with pytest.raises(FileExistsError):
        store.save(note("crashed"))
    assert inventory(tmp_path) == evidence
    assert any(path.name.startswith(".staged-") for path in tmp_path.iterdir())
