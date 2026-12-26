"""Search with SQLite, which comes with Python.

The database only holds what the files say, so it can always be built again. That is why it
never waits for the disk. Before each use it looks for files whose time or size changed, and
reads only those.
"""

import fcntl
import json
import os
import re
import sqlite3
import threading
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from wikianywhere.engines.base import EngineError, Found, Passage
from wikianywhere.engines.plain.draft import INDEX, LOG, RAW, RULES, WIKI
from wikianywhere.engines.plain.pages import Page, name_of, parse
from wikianywhere.vault import SYSTEM_FOLDERS, Vault, VaultPathError, is_text

FORMAT = 1
MAX_PASSAGE = 1500
MAX_TEXT_BYTES = 4 * 1024 * 1024
MAX_SOURCES = 3
PASSAGES_FOR_EACH_PAGE = 2
MAX_WORDS = 64

_CONFLICT = re.compile(r"\.sync-conflict-\d{8}-\d{6}-\w+")
# Japanese, Chinese and Thai write no spaces between words.
_UNSPACED = "\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff"
_CHARACTER = re.compile(f"([{_UNSPACED}])")
_RUN = re.compile(f"[{_UNSPACED}]+|[^\\W{_UNSPACED}]+")

_SCHEMA = """
CREATE TABLE file (
    id INTEGER PRIMARY KEY, path TEXT UNIQUE, stamp INTEGER, size INTEGER, lines INTEGER,
    is_page INTEGER, readable INTEGER, title TEXT, summary TEXT, aliases TEXT, links TEXT
);
CREATE TABLE part (id INTEGER PRIMARY KEY, file INTEGER, heading TEXT, text TEXT);
CREATE INDEX part_of_file ON part (file);
CREATE VIRTUAL TABLE word USING fts5 (
    title, alias, summary, heading, body, tokenize = 'porter unicode61 remove_diacritics 2'
);
"""
# How much a word counts in the title, the other names, the summary, the heading and the text.
_RANK = "bm25(4, 3, 2, 2, 1)"
_QUERY = f"""
SELECT path, heading, text, score FROM (
    SELECT file.path, part.heading, part.text, -word.rank AS score,
        row_number() OVER (PARTITION BY file.id ORDER BY word.rank) AS place
    FROM word JOIN part ON part.id = word.rowid JOIN file ON file.id = part.file
    WHERE word MATCH ? AND rank MATCH '{_RANK}' AND file.is_page = ?
) WHERE place <= ? ORDER BY score DESC, path LIMIT ?
"""  # noqa: S608 - only our own constants


class SearchIndex:
    """What the pages and the sources of one wiki say."""

    def __init__(self, wiki: Path, state: Path) -> None:
        """Index `wiki`, and keep the database in `state`."""
        self._wiki = wiki
        self._state = state
        self._path = state / "search.sqlite3"
        self._vault = Vault(wiki, folders=("wiki", "raw"))
        self._lock = threading.RLock()
        self._connection: sqlite3.Connection | None = None
        self._conflicts: list[str] = []
        self._skipped: dict[str, str] = {}

    def search(self, query: str, limit: int) -> Found:
        """Return the best passages of pages, and of up to three sources."""
        match = _match(query)
        if match is None:
            return Found([])
        with self._current() as database:
            pages = database.execute(_QUERY, (match, 1, PASSAGES_FOR_EACH_PAGE, limit))
            found = [_passage(row) for row in pages]
            sources = database.execute(_QUERY, (match, 0, 1, min(limit, MAX_SOURCES)))
            return Found(found, [_passage(row) for row in sources])

    def refresh(self) -> int:
        """Read the files that changed, and return how many."""
        with self._working() as database:
            return self._refresh(database)

    def pages(self) -> dict[str, Page]:
        """Describe every page, without its text."""
        with self._current() as database:
            rows = database.execute(
                "SELECT path, title, summary, aliases, links, size, lines FROM file"
                " WHERE path LIKE 'wiki/%.md' ORDER BY path"
            )
            return {
                path: Page(
                    path,
                    title,
                    summary,
                    tuple(json.loads(aliases)),
                    tuple(json.loads(links)),
                    size,
                    lines,
                )
                for path, title, summary, aliases, links, size, lines in rows
            }

    def files(self) -> dict[str, int]:
        """Return every file in wiki/ and raw/ with its size."""
        with self._current() as database:
            return dict(database.execute("SELECT path, size FROM file ORDER BY path"))

    def unreadable(self) -> list[str]:
        """Return the pages that are not text in UTF-8."""
        with self._current() as database:
            rows = database.execute(
                "SELECT path FROM file WHERE NOT readable AND path LIKE 'wiki/%.md' ORDER BY path"
            )
            return [path for (path,) in rows]

    def conflicts(self) -> list[str]:
        """Return the copies that Syncthing made of files that changed in two places."""
        with self._current():
            return list(self._conflicts)

    def skipped(self) -> dict[str, str]:
        """Return the files and folders that can't be used, and why."""
        with self._current():
            return dict(self._skipped)

    def close(self) -> None:
        """Let go of the database."""
        with self._lock:
            if self._connection:
                self._connection.close()
                self._connection = None

    def __del__(self) -> None:
        """Let go of the database when nobody uses the index any more."""
        self.close()

    @contextmanager
    def _current(self) -> Iterator[sqlite3.Connection]:
        with self._working() as database:
            self._refresh(database)
            yield database

    @contextmanager
    def _working(self) -> Iterator[sqlite3.Connection]:
        """Give a database that works, and explain what can't be repaired."""
        with self._lock:
            try:
                yield self._open()
            except (sqlite3.OperationalError, OSError) as error:
                self.close()
                raise EngineError(
                    f"the search index can't be used: {error}. Check the server's state folder"
                ) from error

    def _open(self) -> sqlite3.Connection:
        if self._connection:
            return self._connection
        self._state.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Another process, such as `wikianywhere doctor`, may start at the same moment.
        with (self._state / "search.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                self._connection = self._connect()
            except sqlite3.OperationalError:
                raise
            except sqlite3.DatabaseError:  # It is damaged, or from another version.
                for ending in ("", "-wal", "-shm"):
                    with suppress(FileNotFoundError):
                        self._path.with_name(self._path.name + ending).unlink()
                self._connection = self._connect()
        return self._connection

    def _connect(self) -> sqlite3.Connection:
        database = sqlite3.connect(self._path, timeout=30, check_same_thread=False)
        try:
            database.execute("PRAGMA journal_mode = WAL")
            database.execute("PRAGMA synchronous = OFF")
            [(version,)] = database.execute("PRAGMA user_version")
            if version == 0:
                database.executescript(f"BEGIN; {_SCHEMA} PRAGMA user_version = {FORMAT}; COMMIT;")
            elif version != FORMAT:
                raise sqlite3.DatabaseError("another format")
            elif database.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
                raise sqlite3.DatabaseError("damaged")
        except sqlite3.Error:
            database.close()
            raise
        return database

    def _refresh(self, database: sqlite3.Connection) -> int:
        now, known = self._scan(), _known(database)
        if now == known:
            return 0
        with database:
            database.execute("BEGIN IMMEDIATE")
            latest = _known(database)
            if latest != known:  # Another process was faster.
                now, known = self._scan(), latest
            changed = [path for path in now if known.get(path) != now[path]]
            gone = known.keys() - now.keys()
            for path in {*changed, *gone} & known.keys():
                self._forget(database, path)
            for path in changed:
                self._add(database, path, *now[path])
        return len(changed) + len(gone)

    def _scan(self) -> dict[str, tuple[int, int]]:
        """Return the time and size of every file. Hidden files and links don't count."""
        files: dict[str, tuple[int, int]] = {}
        self._conflicts, self._skipped = [], {}
        waiting = ["wiki", "raw"]
        while waiting:
            folder = waiting.pop()
            try:
                found, folders = self._look(folder)
            except (FileNotFoundError, NotADirectoryError):
                continue
            except PermissionError as error:
                if "/" not in folder:
                    raise EngineError(f"the server may not open the folder {folder}") from error
                self._skipped[folder] = "the server may not open this folder"
                continue
            files |= found
            waiting += folders
        self._conflicts.sort()
        return files

    def _look(self, folder: str) -> tuple[dict[str, tuple[int, int]], list[str]]:
        """Return the files in one folder, and the folders."""
        files: dict[str, tuple[int, int]] = {}
        folders: list[str] = []
        for entry in list(os.scandir(self._wiki / folder)):
            path = f"{folder}/{entry.name}"
            if entry.name.startswith("."):
                continue
            if not is_text(entry.name):
                shown = os.fsencode(path).decode("utf-8", "replace")
                self._skipped[shown] = "its name is not UTF-8: rename it"
            elif entry.is_dir(follow_symlinks=False):
                if entry.name not in SYSTEM_FOLDERS:
                    folders.append(path)
            elif entry.is_file(follow_symlinks=False):
                if _CONFLICT.search(entry.name):
                    self._conflicts.append(path)
                    continue
                with suppress(FileNotFoundError):
                    status = entry.stat(follow_symlinks=False)
                    files[path] = (status.st_mtime_ns, status.st_size)
        return files, folders

    @staticmethod
    def _forget(database: sqlite3.Connection, path: str) -> None:
        [(number,)] = database.execute("SELECT id FROM file WHERE path = ?", (path,))
        parts = "SELECT id FROM part WHERE file = ?"
        database.execute(f"DELETE FROM word WHERE rowid IN ({parts})", (number,))  # noqa: S608
        database.execute("DELETE FROM part WHERE file = ?", (number,))
        database.execute("DELETE FROM file WHERE id = ?", (number,))

    def _add(self, database: sqlite3.Connection, path: str, stamp: int, size: int) -> None:
        text = self._text(path)
        is_page = path.startswith(WIKI) and path.endswith(".md")
        if is_page or path.endswith(".md"):
            page = parse(path, text or "")
        else:
            page = Page(path, name_of(path), sections=(("", text or ""),))
        answers = path not in {INDEX, LOG, RULES} and (is_page or path.startswith(RAW))
        names, links = json.dumps(page.aliases), json.dumps(page.links)
        about = (path, stamp, size, page.lines, is_page, text is not None, page.title, page.summary)
        number = database.execute(
            "INSERT INTO file (path, stamp, size, lines, is_page, readable, title, summary,"
            " aliases, links) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*about, names, links),
        ).lastrowid
        if not answers:
            return
        title = page.title if page.title == name_of(path) else f"{page.title} {name_of(path)}"
        parts = [(head, part) for head, section in page.sections for part in _split(section)]
        for heading, part in parts or [("", page.summary or "")]:
            row = database.execute(
                "INSERT INTO part (file, heading, text) VALUES (?, ?, ?)", (number, heading, part)
            ).lastrowid
            words = (title, " ".join(page.aliases), page.summary or "", heading, part)
            database.execute(
                "INSERT INTO word (rowid, title, alias, summary, heading, body)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (row, *map(_spaced, words)),
            )

    def _text(self, path: str) -> str | None:
        try:
            data = self._vault.read_bytes(path, max_bytes=MAX_TEXT_BYTES)
            return None if b"\0" in data else data.decode("utf-8")
        except (OSError, UnicodeDecodeError, VaultPathError):
            return None


def _passage(row: tuple[str, str, str, float]) -> Passage:
    path, heading, text, score = row
    return Passage(path, text, round(score, 3), heading)


def _spaced(text: str) -> str:
    return _CHARACTER.sub(r" \1 ", unicodedata.normalize("NFKC", text))


def _known(database: sqlite3.Connection) -> dict[str, tuple[int, int]]:
    """Return the time and size of every file, as they were when it was read."""
    rows = database.execute("SELECT path, stamp, size FROM file")
    return {path: (stamp, size) for path, stamp, size in rows}


def _match(query: str) -> str | None:
    """Look for any of the words. The ranking puts the pages with most of them first."""
    terms: list[str] = []
    for run in _RUN.findall(unicodedata.normalize("NFKC", query)):
        if not _CHARACTER.match(run) or len(run) == 1:
            terms.append(run)
        else:  # Two characters in a row are the closest thing to a word.
            terms += [f"{run[n]} {run[n + 1]}" for n in range(len(run) - 1)]
    return " OR ".join(f'"{term}"' for term in dict.fromkeys(terms[:MAX_WORDS])) or None


def _split(section: str) -> Iterator[str]:
    """Cut a long section between paragraphs, or anywhere if it has none."""
    part = ""
    for paragraph in re.split(r"\n\s*\n", section):
        piece = paragraph.strip("\n")
        if part and len(part) + len(piece) + 2 > MAX_PASSAGE:
            yield part
            part = ""
        while len(piece) > MAX_PASSAGE:
            cut = piece.rfind(" ", 1, MAX_PASSAGE) if " " in piece[1:MAX_PASSAGE] else MAX_PASSAGE
            yield piece[:cut]
            piece = piece[cut:].lstrip()
        part = f"{part}\n\n{piece}" if part else piece
    if part.strip():
        yield part.strip()
