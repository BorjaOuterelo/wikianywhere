"""Search the wiki with the core's own BM25 index."""

import hashlib
import json
import threading
from dataclasses import dataclass
from pathlib import Path

from wikiport.core import Core

DEFAULT_LIMIT = 5


@dataclass(frozen=True, slots=True)
class Passage:
    """A ranked piece of one wiki page."""

    path: str
    text: str
    score: float


class Search:
    """Keep the derived index in step with the wiki, then query it."""

    def __init__(self, core: Core) -> None:
        """Search the vault that `core` operates on. The index is built on first use."""
        self._core = core
        self._lock = threading.Lock()
        self._indexed: str | None = None

    def query(self, text: str, *, limit: int = DEFAULT_LIMIT) -> list[Passage]:
        """Return the best passages for `text`, most relevant first."""
        with self._lock:
            self._refresh()
            output = self._core.script(
                "retrieve.py", "--top", str(limit), "--no-rerank", "--", text
            )
            return [self._passage(candidate) for candidate in json.loads(output)["candidates"]]

    def _refresh(self) -> None:
        # Obsidian and sync clients edit pages without telling us, so compare the
        # files themselves instead of tracking our own writes.
        current = self._fingerprint()
        if current != self._indexed:
            self._core.script("contextual-prefix.py", "--all", "--no-llm")
            self._core.script("bm25-index.py", "build")
            self._indexed = current

    def _fingerprint(self) -> str:
        digest = hashlib.sha256()
        for page in sorted((self._core.vault / "wiki").rglob("*.md")):
            try:
                status = page.lstat()
            except FileNotFoundError:
                continue
            digest.update(f"{page}\0{status.st_mtime_ns}\0{status.st_size}\n".encode())
        return digest.hexdigest()

    def _passage(self, candidate: dict[str, str | float]) -> Passage:
        chunk = json.loads((self._core.vault / Path(str(candidate["path"]))).read_text("utf-8"))
        return Passage(
            path=str(candidate["page_path"]),
            text=chunk["raw_text"],
            score=round(float(candidate["bm25_score"]), 3),
        )
