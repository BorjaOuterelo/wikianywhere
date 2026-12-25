"""Write a change completely or not at all, and remember it.

One file holds the whole change, with the old and the new contents. Once the disk has
confirmed that file, the change will happen: if anything interrupts it, the next start
finishes it. So the pages themselves need no waiting, however many they are. The same file
is the history that an undo reads.
"""

import base64
import errno
import fcntl
import hashlib
import json
import logging
import os
import re
import stat
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from wikianywhere.engines.base import BusyError, EngineError, PageChangedError, PastChange, Receipt

KEPT_FOR = timedelta(days=90)
MAX_WAIT_SECONDS = 60.0
SETTLE_DELAY_SECONDS = 5.0

_FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
_WRITE = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC
_CHUNK = 1024 * 1024

logger = logging.getLogger("wikianywhere.plain")


@dataclass(frozen=True, slots=True)
class Step:
    """One file before and after a change. None means that there is no file."""

    path: str
    before: bytes | None
    after: bytes | None


@dataclass(frozen=True, slots=True)
class _Record:
    change_id: str
    title: str
    when: str
    steps: list[Step]


class _NotAFileError(EngineError):
    """A folder or a link is where a file should be."""


class Journal:
    """The changes of one wiki."""

    def __init__(
        self, wiki: Path, state: Path, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        """Change files in `wiki` and keep the history in `state`."""
        self._wiki = wiki
        self._state = state
        self._history = state / "history"
        self._clock = clock
        self._lock = threading.RLock()
        self._locks = 0
        # Complete, but perhaps not on the disk yet.
        self._written: dict[str, _Record] = {}
        self._timer: threading.Timer | None = None

    def write(self, change_id: str, title: str, make: Callable[[], Sequence[Step]]) -> Receipt:
        """Make a change. `make` returns its steps, and runs when no other change can.

        Writing the same `change_id` again changes nothing and returns the first receipt.
        """
        with self._explained(), self.locked():
            self._finish()
            if self._exists(change_id):
                return _receipt(self._load(change_id))
            record = _Record(change_id, title, self._clock().isoformat(), list(make()))
            for step in record.steps:
                if self._read(step.path) != step.before:
                    raise PageChangedError(f"{step.path} changed since the preview")
            self._record(record)
            try:
                self._swap(record.steps)
            except OSError as error:
                self._take_back(record, error)
                raise
            self._written[change_id] = record
        return _receipt(record)

    def recover(self) -> list[str]:
        """Finish interrupted changes. Return the files that someone edited since."""
        with self._explained(), self.locked():
            return self._finish()

    def past(self, limit: int = 10) -> list[PastChange]:
        """Return the latest changes, newest first."""
        found: list[PastChange] = []
        for name in self._names():
            if len(found) == limit:
                break
            if head := self._head(name):
                found.append(PastChange(head["id"], head["when"], head["title"]))
        return found

    def steps(self, change_id: str | None) -> tuple[PastChange, list[Step]]:
        """Return the steps of one change, or of the latest."""
        names = self._names()
        if not names:
            raise EngineError("there is no history yet, so there is nothing to undo")
        if change_id is None:
            change_id = names[0]
        elif change_id not in names:
            raise EngineError(f"there is no change {change_id!r} in the history of 90 days")
        with self._explained():
            record = self._load(change_id)
        return PastChange(record.change_id, record.when, record.title), record.steps

    def settle_soon(self) -> None:
        """Do `settle` in the background, once for a series of changes."""
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(SETTLE_DELAY_SECONDS, self._settle_in_background)
            self._timer.daemon = True
            self._timer.start()

    def close(self) -> None:
        """Settle now, because the server stops."""
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None
        if self._written:
            self._settle_in_background()

    def _settle_in_background(self) -> None:
        try:
            self.settle()
        except (EngineError, OSError) as error:
            logger.warning("A change will be checked again at the next start: %s", error)

    def settle(self) -> None:
        """Wait until finished changes are on the disk, then forget old ones."""
        with self._explained(), self.locked():
            for change_id, record in list(self._written.items()):
                self._sync(record.steps)
                self._mark_done(change_id)
                del self._written[change_id]
            self._prune()

    @contextmanager
    def locked(self) -> Iterator[None]:
        """Keep every other writer out, in this process and in others."""
        end = time.monotonic() + MAX_WAIT_SECONDS
        if not self._lock.acquire(timeout=MAX_WAIT_SECONDS):
            raise BusyError("another change is being written")
        try:
            if self._locks:
                yield
                return
            self._history.mkdir(mode=0o700, parents=True, exist_ok=True)
            descriptor = os.open(self._state / "lock", os.O_WRONLY | os.O_CREAT | os.O_CLOEXEC)
            self._locks += 1
            try:
                _wait_for(descriptor, end)
                yield
            finally:
                self._locks -= 1
                os.close(descriptor)
        finally:
            self._lock.release()

    # Records: one line with a checksum, one that is quick to read, and one with the contents.

    def _record(self, record: _Record) -> None:
        contents: dict[str, str] = {}

        def store(data: bytes | None) -> str | None:
            if data is None:
                return None
            name = hashlib.sha256(data).hexdigest()
            contents.setdefault(name, base64.b64encode(data).decode())
            return name

        steps = [[step.path, store(step.before), store(step.after)] for step in record.steps]
        head = {"id": record.change_id, "title": record.title, "when": record.when, "steps": steps}
        body = f"{json.dumps(head)}\n{json.dumps(contents)}\n".encode()
        path = self._path(record.change_id)
        try:
            descriptor = os.open(path, _WRITE, 0o600)
            try:
                _write_all(descriptor, f"{hashlib.sha256(body).hexdigest()}\n".encode() + body)
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            _sync_folder(self._history)
        except OSError:
            path.unlink(missing_ok=True)
            raise

    def _load(self, change_id: str) -> _Record:
        checksum, _, body = self._path(change_id).read_bytes().partition(b"\n")
        if checksum.decode(errors="replace") != hashlib.sha256(body).hexdigest():
            raise EngineError(f"the record of {change_id} is damaged")
        first, second = body.splitlines()
        head, contents = json.loads(first), json.loads(second)

        def load(name: str | None) -> bytes | None:
            return None if name is None else base64.b64decode(contents[name])

        steps = [Step(path, load(before), load(after)) for path, before, after in head["steps"]]
        return _Record(head["id"], head["title"], head["when"], steps)

    def _head(self, change_id: str) -> dict[str, Any] | None:
        try:
            with self._path(change_id).open("rb") as file:
                file.readline()
                head: dict[str, Any] = json.loads(file.readline())
        except (OSError, ValueError):
            return None
        return head

    def _names(self) -> list[str]:
        """Return the changes in the history, newest first."""
        try:
            with os.scandir(self._history) as entries:
                times = {
                    entry.name.removesuffix(".json"): entry.stat().st_mtime_ns
                    for entry in entries
                    if entry.name.endswith(".json")
                }
        except FileNotFoundError:
            return []
        return sorted(times, key=lambda name: times[name], reverse=True)

    def _exists(self, change_id: str) -> bool:
        return self._path(change_id).exists()

    def _path(self, change_id: str) -> Path:
        if not re.fullmatch(r"[a-z0-9-]+", change_id):
            raise EngineError(f"{change_id!r} is not the name of a change")
        return self._history / f"{change_id}.json"

    def _done(self, change_id: str) -> Path:
        return self._history / f"{change_id}.done"

    def _mark_done(self, change_id: str) -> None:
        os.close(os.open(self._done(change_id), _WRITE, 0o600))

    # Finishing

    def _finish(self) -> list[str]:
        """Repeat what an interrupted change had left to do."""
        records = self._unfinished()
        if not records:
            return []
        known: dict[str, list[bytes | None]] = {}
        wanted: dict[str, bytes | None] = {}
        for record in records:
            for step in record.steps:
                known.setdefault(step.path, []).extend((step.before, step.after))
                wanted[step.path] = step.after
        edited: list[str] = []
        steps: list[Step] = []
        for path, after in wanted.items():
            try:
                now = self._read(path)
            except _NotAFileError:
                edited.append(path)
                continue
            if now == after:
                continue
            # After a power cut, a new file can be there without its contents.
            if now in known[path] or now == b"":
                steps.append(Step(path, now, after))
            else:
                edited.append(path)
                *folders, name = path.split("/")
                with suppress(FileNotFoundError), self._folder(folders) as folder:
                    _remove_draft(folder, name)
        self._swap(steps)
        self._sync([Step(path, None, wanted[path]) for path in wanted.keys() - {*edited}])
        for record in records:
            self._mark_done(record.change_id)
        logger.info("Finished %d interrupted change(s)", len(records))
        return edited

    def _take_back(self, record: _Record, reason: OSError) -> None:
        """Restore the old files after a failure, or leave the change to be finished later."""
        undone = [Step(step.path, step.after, step.before) for step in record.steps]
        try:
            self._swap([step for step in undone if self._read(step.path) != step.after])
        except OSError as error:
            raise EngineError(
                f"the change was recorded, but {_reason(reason, 'its folders')}. "
                "Apply it again later to finish it"
            ) from error
        self._path(record.change_id).unlink()

    def _unfinished(self) -> list[_Record]:
        with os.scandir(self._history) as entries:
            names = {entry.name for entry in entries}
        waiting = [
            name.removesuffix(".json")
            for name in names
            if name.endswith(".json") and name.replace(".json", ".done") not in names
        ]
        records = []
        for change_id in waiting:
            if change_id in self._written:
                continue
            try:
                records.append(self._load(change_id))
            except (EngineError, ValueError):
                # The power went out before the record was complete, so nothing was changed.
                self._path(change_id).unlink()
        return sorted(records, key=lambda record: record.when)

    def _prune(self) -> None:
        limit = self._clock() - KEPT_FOR
        names = self._names()
        oldest = self._head(names[-1]) if names else None
        if oldest is None or datetime.fromisoformat(oldest["when"]) >= limit:
            return
        remembered: set[str] = set()
        for name in names:
            head = self._head(name)
            paths = {step[0] for step in head["steps"]} if head else set()
            old = head is None or datetime.fromisoformat(head["when"]) < limit
            if old and paths <= remembered and self._done(name).exists():
                self._path(name).unlink()
                self._done(name).unlink()
            remembered |= paths

    # Files. Every folder is opened from the one above, and links are never followed.

    def _read(self, path: str) -> bytes | None:
        *folders, name = path.split("/")
        try:
            with self._folder(folders) as folder:
                descriptor = os.open(name, _READ, dir_fd=folder)
                with os.fdopen(descriptor, "rb") as file:
                    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                        raise _NotAFileError(f"{path} is not a regular file")
                    return file.read()
        except FileNotFoundError:
            return None
        except OSError as error:
            if error.errno in {errno.EISDIR, errno.ENOTDIR, errno.ELOOP}:
                raise _NotAFileError(f"{path} is not a regular file") from error
            raise EngineError(f"{path} can't be opened: {error.strerror}") from error

    def _swap(self, steps: Sequence[Step]) -> None:
        """Put the new contents in place. New files come first, so nothing is ever missing."""
        for step in sorted(steps, key=lambda step: step.after is None):
            *folders, name = step.path.split("/")
            with self._folder(folders, create=step.after is not None) as folder:
                if step.after is None:
                    os.unlink(name, dir_fd=folder)
                    continue
                try:
                    _replace(folder, name, step)
                except OSError:
                    _remove_draft(folder, name)
                    raise

    def _sync(self, steps: Sequence[Step]) -> None:
        for step in steps:
            *folders, name = step.path.split("/")
            try:
                with self._folder(folders) as folder:
                    if step.after is not None:
                        descriptor = os.open(name, _READ, dir_fd=folder)
                        try:
                            os.fsync(descriptor)
                        finally:
                            os.close(descriptor)
                    os.fsync(folder)
            except FileNotFoundError:  # Someone moved or deleted it since.
                continue

    @contextmanager
    def _folder(self, names: Sequence[str], *, create: bool = False) -> Iterator[int]:
        descriptor = os.open(self._wiki, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            for name in names:
                if create:
                    _ensure_folder(name, descriptor)
                following = os.open(name, _FOLDER, dir_fd=descriptor)
                os.close(descriptor)
                descriptor = following
            yield descriptor
        finally:
            os.close(descriptor)

    @contextmanager
    def _explained(self) -> Iterator[None]:
        try:
            yield
        except OSError as error:
            raise EngineError(f"nothing was written: {_reason(error, 'its folders')}") from error


def _receipt(record: _Record) -> Receipt:
    return Receipt(record.change_id, [step.path for step in record.steps])


def _ensure_folder(name: str, parent: int) -> None:
    try:
        os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        os.mkdir(name, dir_fd=parent)


def _draft_of(name: str) -> str:
    # Always the same for a file, so that finishing a change also cleans up.
    return f".{hashlib.sha256(name.encode()).hexdigest()[:16]}.wikianywhere"


def _replace(folder: int, name: str, step: Step) -> None:
    """Write next to the file, then swap, so that a reader never sees half a page."""
    draft = _draft_of(name)
    descriptor = os.open(draft, _WRITE, 0o666, dir_fd=folder)
    try:
        if step.before is not None:
            mode = os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode
            os.fchmod(descriptor, stat.S_IMODE(mode))
        _write_all(descriptor, step.after or b"")
    finally:
        os.close(descriptor)
    os.rename(draft, name, src_dir_fd=folder, dst_dir_fd=folder)


def _remove_draft(folder: int, name: str) -> None:
    with suppress(OSError):
        os.unlink(_draft_of(name), dir_fd=folder)


def _write_all(descriptor: int, data: bytes) -> None:
    rest = memoryview(data)
    while rest:
        rest = rest[os.write(descriptor, rest[:_CHUNK]) :]


def _sync_folder(folder: Path) -> None:
    descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _wait_for(descriptor: int, end: float) -> None:
    while True:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if time.monotonic() >= end:
                raise BusyError("another program is changing the wiki") from None
            time.sleep(0.05)
        else:
            return


def _reason(error: OSError, folder: str) -> str:
    if error.errno in {errno.ENOSPC, errno.EDQUOT}:
        return "the disk is full"
    if error.errno in {errno.EACCES, errno.EPERM, errno.EROFS}:
        return f"the server may not write in {folder}. It runs as the user {os.getuid()}"
    return f"the disk answered {error.strerror!r}"
