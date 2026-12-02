"""Immutable scratch archives; edited Markdown stays separate from generated truth."""

# pyright: reportPrivateUsage=false

import ctypes
import errno
import fcntl
import hashlib
import os
import re
import stat
import sys
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import full_note as full
from .generation import _json, _load

_LOCK = ".full-note.lock"
_COMMITTED = re.compile(r"g-[0-9a-f]{64}")
_FILES = {"snapshot.json", "full-note.json", "generated.md", "note.md", "manifest.json"}
_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _name(generation_id: str) -> str:
    if type(generation_id) is not str or not generation_id.strip():
        raise ValueError("A nonblank generation identity is required")
    if ".." in Path(generation_id).parts:
        raise ValueError("Generation identity must not contain parent traversal")
    # Host identities can include slashes. They never become path components.
    return "g-" + _hash(generation_id.encode("utf-8"))


def _identity(info: os.stat_result) -> tuple[int, int]:
    return info.st_dev, info.st_ino


def _ordinary(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Archive files and lock must be ordinary regular files with one link")


def _root(path: Path) -> int:
    if ".." in path.parts:
        raise ValueError("Storage must not contain parent traversal")
    absolute = path.absolute()
    fd = os.open(absolute.anchor, _DIRECTORY)
    try:
        for part in absolute.parts[1:]:
            child = os.open(part, _DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _check_root(path: Path, fd: int) -> None:
    current = _root(path)
    try:
        if _identity(os.fstat(current)) != _identity(os.fstat(fd)):
            raise ValueError("Storage directory changed during the operation")
    finally:
        os.close(current)


def _check_entry(parent: int, name: str, fd: int) -> None:
    if _identity(os.stat(name, dir_fd=parent, follow_symlinks=False)) != _identity(os.fstat(fd)):
        raise ValueError("Archive path changed during the operation")


@contextmanager
def _locked(path: Path) -> Generator[int]:
    root = _root(path)
    lock: int | None = None
    try:
        lock = os.open(
            _LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=root
        )
        _ordinary(os.fstat(lock))
        # Independent open descriptions serialize both threads and processes.
        fcntl.flock(lock, fcntl.LOCK_EX)
        _check_entry(root, _LOCK, lock)
        _check_root(path, root)
        yield root
        _check_entry(root, _LOCK, lock)
        _check_root(path, root)
    finally:
        # Keep the lock inode permanently. Closing releases flock, even after an interrupt.
        if lock is not None:
            os.close(lock)
        os.close(root)


def _read(parent: int, name: str) -> bytes:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    try:
        before = os.fstat(fd)
        _ordinary(before)
        with os.fdopen(os.dup(fd), "rb") as stream:
            data = stream.read()
        after = os.fstat(fd)

        def stamp(info: os.stat_result) -> tuple[int, ...]:
            # Reading can update atime itself; only content/identity metadata matters here.
            return (
                info.st_dev,
                info.st_ino,
                info.st_mode,
                info.st_nlink,
                info.st_size,
                info.st_mtime_ns,
                info.st_ctime_ns,
            )

        if stamp(before) != stamp(after) or len(data) != after.st_size:
            raise ValueError("Archive file changed while being read")
        _check_entry(parent, name, fd)
        return data
    finally:
        os.close(fd)


def _write(parent: int, name: str, data: bytes) -> None:
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
    try:
        with os.fdopen(os.dup(fd), "wb") as stream:
            if stream.write(data) != len(data):
                raise OSError("Short archive write")
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(fd)


def _manifest(note: full.FullNote, files: dict[str, bytes]) -> bytes:
    return (
        _json(
            {
                "version": 1,
                "kind": "offline-full-note-generation",
                "generation_id": note.generation_id,
                "snapshot_id": note.snapshot.snapshot_id,
                "binding": note.binding,
                "editable": "note.md",
                "files": {name: _hash(data) for name, data in files.items()},
            }
        )
        + "\n"
    ).encode("utf-8")


def _baseline(note: full.FullNote) -> dict[str, bytes]:
    text = full.render(note).encode("utf-8")
    return {
        "snapshot.json": (_json(full.snapshot_data(note.snapshot)) + "\n").encode("utf-8"),
        "full-note.json": full.dumps(note).encode("utf-8"),
        "generated.md": text,
        "note.md": text,
    }


def _publish(parent: int, stage: str, final: str) -> None:
    """Atomic no-replace rename on the two supported prototype platforms."""
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        if sys.platform == "darwin":
            rename = libc.renameatx_np
            flag = 4  # RENAME_EXCL
        elif sys.platform == "linux":
            rename = libc.renameat2
            flag = 1  # RENAME_NOREPLACE
        else:
            raise OSError(errno.ENOTSUP, "No exclusive directory rename on this platform")
    except AttributeError as error:
        raise OSError(errno.ENOTSUP, "Exclusive directory rename is unavailable") from error
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(parent, stage.encode(), parent, final.encode(), flag) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), final)


@dataclass(frozen=True, slots=True)
class Saved:
    path: Path
    generation_id: str
    binding: str


@dataclass(frozen=True, slots=True)
class Inspection:
    saved: Saved
    note: full.FullNote
    markdown: str
    markdown_bytes: bytes
    markdown_changed: bool


def _inspect(parent: int, name: str, root_path: Path) -> Inspection:
    directory = os.open(name, _DIRECTORY, dir_fd=parent)
    try:
        if set(os.listdir(directory)) != _FILES:
            raise ValueError("Generation has missing or unrecognized files")
        data = {filename: _read(directory, filename) for filename in sorted(_FILES)}
        note = full.loads(data["full-note.json"].decode("utf-8"))
        saved_snapshot = full.snapshot_from_data(_load(data["snapshot.json"].decode("utf-8")))
        if saved_snapshot != note.snapshot:
            raise ValueError("Saved complete snapshot differs from the full note")
        baseline = _baseline(note)
        for filename in ("snapshot.json", "full-note.json", "generated.md"):
            if data[filename] != baseline[filename]:
                raise ValueError("Immutable archive content differs from its validated baseline")
        # Parse strictly even though byte equality also enforces the complete manifest schema.
        _load(data["manifest.json"].decode("utf-8"))
        if data["manifest.json"] != _manifest(note, baseline):
            raise ValueError("Generation manifest differs from the validated baseline")
        if _COMMITTED.fullmatch(name) and name != _name(note.generation_id):
            raise ValueError("Generation path differs from its saved host identity")
        current = data["note.md"]
        text = current.decode("utf-8", errors="strict")
        # Recheck the entire read set for external editing/drift across validation.
        if any(_read(directory, filename) != value for filename, value in data.items()):
            raise ValueError("Generation changed during inspection")
        _check_entry(parent, name, directory)
        return Inspection(
            Saved(root_path / name, note.generation_id, note.binding),
            note,
            text,
            current,
            _hash(current) != _hash(baseline["note.md"]),
        )
    finally:
        os.close(directory)


class Store:
    """Explicit existing scratch directory; no current/accepted pointer or recovery."""

    def __init__(self, root: Path):
        self.root = root.absolute()
        # Validate the caller's original path before absolute() can normalize it.
        fd = _root(root)
        os.close(fd)

    def save(self, note: full.FullNote) -> Saved:
        if type(note) is not full.FullNote:
            raise TypeError("Saving needs a FullNote")
        note.validate()
        name = _name(note.generation_id)
        files = _baseline(note)
        files["manifest.json"] = _manifest(note, files)
        with _locked(self.root) as parent:
            # The retained lock spans checks, claim, stage writes, reload and publication.
            if name in os.listdir(parent):
                raise FileExistsError("Generation already exists; no overwrite is permitted")
            # Claims survive every failure; never reuse a possibly published identity.
            _write(parent, ".claim-" + name, note.binding.encode("ascii") + b"\n")
            os.fsync(parent)
            stage = ".staged-" + uuid.uuid4().hex
            os.mkdir(stage, mode=0o700, dir_fd=parent)
            directory = os.open(stage, _DIRECTORY, dir_fd=parent)
            try:
                for filename, data in files.items():
                    _write(directory, filename, data)
                os.fsync(directory)
                staged = _inspect(parent, stage, self.root)
                if (
                    staged.note != note
                    or staged.markdown_changed
                    or staged.markdown_bytes != files["generated.md"]
                ):
                    raise ValueError(
                        "Staged generation failed the serialization/render cross-check"
                    )
                _check_entry(parent, stage, directory)
                _check_root(self.root, parent)
                _publish(parent, stage, name)
                # Failure/interrupt here may leave a complete committed generation. Never roll back.
                os.fsync(parent)
            finally:
                os.close(directory)
        return Saved(self.root / name, note.generation_id, note.binding)

    def load(self, generation_id: str) -> Inspection:
        name = _name(generation_id)
        with _locked(self.root) as parent:
            result = _inspect(parent, name, self.root)
            if result.note.generation_id != generation_id:
                raise ValueError("Saved generation identity differs from the requested one")
            return result

    def list_generations(self) -> tuple[Saved, ...]:
        """Inspect every committed generation; corruption fails the whole listing closed."""
        with _locked(self.root) as parent:
            return tuple(
                _inspect(parent, name, self.root).saved
                for name in sorted(os.listdir(parent))
                if _COMMITTED.fullmatch(name)
            )
