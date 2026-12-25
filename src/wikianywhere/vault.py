"""Read vault files without ever leaving the folders the owner chose to share."""

import hashlib
import os
import stat
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_FOLDERS = ("wiki", "inbox", ".raw")
DEFAULT_MAX_BYTES = 1024 * 1024
DEFAULT_LIST_LIMIT = 200

SYSTEM_FOLDERS = frozenset({"@eaDir", "#recycle"})
"""What a Synology NAS adds to every shared folder: previews and deleted files."""

_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


class VaultPathError(ValueError):
    """The path is not one that clients may read."""


@dataclass(frozen=True)
class Note:
    """The content of one file and the hash that identifies this version of it."""

    path: str
    text: str
    sha256: str


@dataclass(frozen=True)
class Entry:
    """One file in a listing."""

    path: str
    size: int
    modified: str


@dataclass(frozen=True)
class Listing:
    """One page of files and how many there are in total."""

    entries: list[Entry]
    total: int


class Vault:
    """Confined, read-only access to a vault."""

    def __init__(
        self,
        root: Path,
        *,
        folders: Sequence[str] = DEFAULT_FOLDERS,
        max_bytes: int = DEFAULT_MAX_BYTES,
    ) -> None:
        """Share only `folders` under `root`, and no file above `max_bytes`."""
        self.root = root
        self.folders = tuple(folders)
        self.max_bytes = max_bytes

    def read(self, path: str, *, max_bytes: int | None = None) -> Note:
        """Return one UTF-8 file."""
        data = self.read_bytes(path, max_bytes=max_bytes or self.max_bytes)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise VaultPathError(f"{path} is not UTF-8 text") from error
        return Note(path=path, text=text, sha256=hashlib.sha256(data).hexdigest())

    def list_files(
        self, folder: str, *, limit: int = DEFAULT_LIST_LIMIT, offset: int = 0
    ) -> Listing:
        """Return visible files under `folder`, sorted by path."""
        folder = folder.removesuffix("/")
        parts = self._parts(folder)
        steps = [self.root.joinpath(*parts[: end + 1]) for end in range(len(parts))]
        if any(step.is_symlink() for step in steps):
            raise VaultPathError(f"{folder} is a symbolic link")
        entries = sorted(self._walk(folder), key=lambda entry: entry.path)
        return Listing(entries=entries[offset : offset + limit], total=len(entries))

    def check(self, path: str) -> None:
        """Refuse a path that clients may not use. The file may be binary or missing."""
        self._parts(path)

    def _parts(self, path: str) -> list[str]:
        parts = path.split("/")
        shared = parts[0] in self.folders
        hidden = any(part.startswith(".") for part in parts[1:])
        malformed = any(not part or "\\" in part or "\0" in part for part in parts)
        if not shared or hidden or malformed:
            shared_folders = ", ".join(self.folders)
            raise VaultPathError(f"{path!r} is not a visible path under: {shared_folders}")
        return parts

    def read_bytes(self, path: str, *, max_bytes: int) -> bytes:
        """Return one file of any type."""
        # Opening each folder relative to the previous one, never following links,
        # means a link swapped in halfway can't redirect the read.
        *folders, name = self._parts(path)
        directory = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            for folder in folders:
                following = self._open(folder, _DIRECTORY_FLAGS, directory, path)
                os.close(directory)
                directory = following
            descriptor = self._open(name, _FILE_FLAGS, directory, path)
        finally:
            os.close(directory)
        with os.fdopen(descriptor, "rb") as file:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise VaultPathError(f"{path} is not a regular file")
            data = file.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise VaultPathError(f"{path} is larger than {max_bytes} bytes")
        return data

    @staticmethod
    def _open(name: str, flags: int, directory: int, path: str) -> int:
        try:
            try:
                return os.open(name, flags, dir_fd=directory)
            except FileNotFoundError:
                return os.open(_other_spelling(name, directory), flags, dir_fd=directory)
        except FileNotFoundError:
            raise FileNotFoundError(f"{path} does not exist") from None
        except OSError as error:
            raise VaultPathError(f"{path} can't be opened: {error.strerror}") from error

    def _walk(self, folder: str) -> list[Entry]:
        entries: list[Entry] = []
        for directory, folders, names in os.walk(self.root / folder, followlinks=False):
            folders[:] = [
                name
                for name in folders
                if not name.startswith(".") and name not in SYSTEM_FOLDERS and is_text(name)
            ]
            for name in filter(is_text, names):
                file = Path(directory, name)
                try:
                    status = file.lstat()
                except FileNotFoundError:  # a sync client removed it while we looked
                    continue
                if name.startswith(".") or not stat.S_ISREG(status.st_mode):
                    continue
                modified = datetime.fromtimestamp(status.st_mtime, UTC)
                entries.append(
                    Entry(
                        path=file.relative_to(self.root).as_posix(),
                        size=status.st_size,
                        modified=modified.isoformat(timespec="seconds"),
                    )
                )
        return entries


def is_text(name: str) -> bool:
    """Tell if a name is UTF-8. Names from old zip files may not be, and can't be sent."""
    try:
        name.encode()
    except UnicodeEncodeError:
        return False
    return True


def _other_spelling(name: str, directory: int) -> str:
    """Find a name with accents that the disk stores in another Unicode form, as a Mac does."""
    if not name.isascii():
        wanted = unicodedata.normalize("NFC", name)
        for other in os.listdir(directory):
            if unicodedata.normalize("NFC", other) == wanted:
                return other
    return name
