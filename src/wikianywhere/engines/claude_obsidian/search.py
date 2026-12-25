"""Search the wiki with the core's own BM25 index."""

import hashlib
import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path

from wikianywhere.engines.claude_obsidian.core import Core, CoreError

DEFAULT_LIMIT = 5
# Long enough for the next change of a series to arrive first.
REFRESH_DELAY_SECONDS = 3.0
MAX_WAIT_SECONDS = 10.0

logger = logging.getLogger("wikianywhere.search")


@dataclass(frozen=True)
class Passage:
    """A ranked piece of one wiki page."""

    path: str
    text: str
    score: float


class Search:
    """Keep the derived index in step with the wiki, then query it."""

    def __init__(
        self,
        core: Core,
        *,
        refresh_delay: float | None = None,
        max_wait: float = MAX_WAIT_SECONDS,
    ) -> None:
        """Search the vault that `core` operates on.

        A search always updates the index first if a page changed. With `refresh_delay`,
        `refresh_soon` does it earlier, in the background, so that the search needn't wait.
        While others write for longer than `max_wait`, a search uses the index as it is.
        """
        self._core = core
        self._indexed: str | None = None
        self._refresh_delay = refresh_delay
        self._max_wait = max_wait
        self._timer: threading.Timer | None = None

    @property
    def is_fresh(self) -> bool:
        """Whether the index matches the pages."""
        return self._indexed == self._fingerprint()

    def refresh_soon(self) -> None:
        """Update the index in the background, once for a series of changes."""
        if self._refresh_delay is None:
            return
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(self._refresh_delay, self._refresh_in_background)
        self._timer.daemon = True
        self._timer.start()

    def _refresh_in_background(self) -> None:
        try:
            self._refresh(wait=None)
        except (CoreError, OSError) as error:
            logger.warning("The search index will be updated by the next search: %s", error)

    def query(self, text: str, *, limit: int = DEFAULT_LIMIT) -> list[Passage]:
        """Return the best passages for `text`, most relevant first."""
        self._refresh(wait=self._max_wait if self._indexed else None)
        output = self._core.script("retrieve.py", "--top", str(limit), "--no-rerank", "--", text)
        passages = [self._passage(candidate) for candidate in json.loads(output)["candidates"]]
        return [passage for passage in passages if passage is not None]

    def _refresh(self, *, wait: float | None) -> None:
        # Obsidian and sync clients edit pages without telling us, so compare the
        # files themselves instead of tracking our own writes.
        if self.is_fresh or not self._core.writing.acquire(timeout=-1 if wait is None else wait):
            return
        try:
            current = self._fingerprint()
            if current != self._indexed:
                self._core.script("contextual-prefix.py", "--all", "--no-llm")
                self._core.script("bm25-index.py", "build")
                self._indexed = current
        finally:
            self._core.writing.release()

    def _fingerprint(self) -> str:
        digest = hashlib.sha256()
        for page in sorted((self._core.vault / "wiki").rglob("*.md")):
            try:
                status = page.lstat()
            except FileNotFoundError:
                continue
            digest.update(f"{page}\0{status.st_mtime_ns}\0{status.st_size}\n".encode())
        return digest.hexdigest()

    def _passage(self, candidate: dict[str, str | float]) -> Passage | None:
        try:
            text = (self._core.vault / Path(str(candidate["path"]))).read_text("utf-8")
        except FileNotFoundError:
            return None  # The index was updated after the search.
        chunk = json.loads(text)
        return Passage(
            path=str(candidate["page_path"]),
            text=chunk["raw_text"],
            score=round(float(candidate["bm25_score"]), 3),
        )
