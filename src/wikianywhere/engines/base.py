"""What the server and a wiki engine say to each other.

An engine decides how one wiki is searched, checked and changed. The server does the rest:
sign-in, reading files, holding previews, several wikis, tools and skills.
"""

import re
import secrets
import unicodedata
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from wikianywhere.skills import GENERAL_SKILLS

API = 1
MAX_ID_WORDS = 5
_ID_CHARACTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # none that look alike


class EngineError(Exception):
    """The engine can't do this. The message tells Claude what to do next."""


class PageChangedError(EngineError):
    """A file changed since it was read. The answer is to read it again."""


class BusyError(EngineError):
    """Another change is being written. The same request can work a moment later."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Edit(_Model):
    """Replace one exact piece of text. It must occur exactly once in the file."""

    old: str = Field(min_length=1)
    new: str


class FileChange(_Model):
    """A new file, a full replacement, or edits to an existing file."""

    path: str = Field(description="Path from the wiki's folder, such as wiki/bikes/Brakes.md")
    content: str | None = Field(default=None, description="The whole file")
    edits: list[Edit] | None = Field(
        default=None, description="Exact replacements in an existing file. Prefer this to content."
    )
    expected_sha256: str | None = Field(
        default=None,
        description="The hash from read_pages. Required to replace an existing file with content.",
    )

    @model_validator(mode="after")
    def _one_kind_of_change(self) -> Self:
        if (self.content is None) == (not self.edits):
            raise ValueError("give either content or edits")
        return self


class Change(_Model):
    """Everything that belongs together. An engine may extend this with fields of its own."""

    title: str = Field(min_length=1, max_length=200, description="What changes, in a few words")
    note: str = Field(default="", description="One or two sentences for the log")
    files: list[FileChange] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _single_line(cls, title: str) -> str:
        if len(title.splitlines()) != 1 or not title.strip():
            raise ValueError("the title must fit on one line")
        return title.strip()


# Types that tools return can't use slots: the SDK reads defaults from class attributes.
@dataclass(frozen=True)
class FileSummary:
    """What a change does to one file."""

    path: str
    action: Literal["create", "replace", "move", "delete", "unchanged"]
    added: int = 0
    removed: int = 0
    source: str | None = None


@dataclass(frozen=True)
class Plan:
    """A checked change that was not made yet. It can be applied if it has no problems."""

    change_id: str
    files: list[FileSummary]
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    payload: Any = field(default=None, repr=False)
    """Whatever the engine needs to apply exactly this plan. The server never looks at it."""


@dataclass(frozen=True)
class Receipt:
    """Proof of a change."""

    change_id: str
    paths: list[str]


@dataclass(frozen=True)
class Passage:
    """A ranked piece of one page or source."""

    path: str
    text: str
    score: float
    heading: str = ""


@dataclass(frozen=True)
class Found:
    """The best passages, first from pages and then from sources."""

    pages: list[Passage]
    sources: list[Passage] = field(default_factory=list)


@dataclass(frozen=True)
class Finding:
    """One problem that code can find."""

    kind: str
    path: str
    detail: str


@dataclass(frozen=True)
class PastChange:
    """One earlier change."""

    change_id: str
    when: str
    title: str


@dataclass(frozen=True)
class Overview:
    """What a new chat needs to know about a wiki.

    `notes` says what is wrong with the wiki as a whole, such as an interrupted change.
    """

    rules: str
    index: str
    recent: str
    changes: list[PastChange] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Tool:
    """An extra tool. Its function reads, or returns a `Plan` for the user to approve.

    The name, the description and the parameters come from the function. Declare `Plan` as
    its return type if it plans a change.
    """

    function: Callable[..., Any]
    title: str


class Engine(ABC):
    """One wiki, and one way to work with it. Every method may be called from any thread."""

    api: ClassVar[int]
    """The version of this interface that the engine was written for: `api = 1`."""
    folders: ClassVar[Sequence[str]] = ("wiki", "raw")
    writable: ClassVar[Sequence[str]] = ("wiki", "raw")
    change: ClassVar[type[Change]] = Change
    skills: ClassVar[Path] = GENERAL_SKILLS
    can_undo: ClassVar[bool] = False

    def __init_subclass__(cls, **options: Any) -> None:
        """Notice whether the engine can undo changes."""
        super().__init_subclass__(**options)
        cls.can_undo = cls.undo is not Engine.undo

    def __init__(self, wiki: Path, state: Path) -> None:
        """Work on the folder `wiki`. Keep an index or a history in `state`, outside of it."""
        self.wiki = wiki
        self.state = state

    @abstractmethod
    def create(self) -> bool:
        """Make a new wiki. Return False, and change nothing, if there is one already."""

    @abstractmethod
    def open(self) -> Overview:
        """Say what a new chat should know. Leave out what is missing instead of failing."""

    @abstractmethod
    def search(self, query: str, limit: int) -> Found:
        """Find the best passages. Include pages that were edited outside of this server."""

    @abstractmethod
    def check(self) -> list[Finding]:
        """Find problems. Change nothing."""

    @abstractmethod
    def plan(self, change: Change) -> Plan:
        """Check a change and describe it. Write nothing in the wiki.

        List what stops it in `problems`. Raise `EngineError` if it makes no sense at all.
        """

    @abstractmethod
    def apply(self, plan: Plan) -> Receipt:
        """Make exactly the change that was planned, completely or not at all.

        Raise `PageChangedError` if a file is not the one that was planned with.
        The server calls this for one plan at a time in each wiki.
        """

    def undo(self, change_id: str | None) -> Plan:
        """Plan the opposite of an earlier change, or of the latest one."""
        raise NotImplementedError

    def tools(self) -> Sequence[Tool]:
        """Return extra tools. Every wiki of a server must return the same ones."""
        return ()

    def warm(self) -> None:
        """Get ready, in a thread of its own. Called once, when the server starts."""
        return

    def close(self) -> None:  # noqa: B027 - optional
        """Finish what still waits. Called when the server stops, which must not take long."""


def new_change_id(title: str, now: datetime | None = None) -> str:
    """Name a change so that people can read it, such as `2026-12-25-brake-pads-k3f9`."""
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    words = re.findall(r"[a-z0-9]+", plain)[:MAX_ID_WORDS]
    end = "".join(secrets.choice(_ID_CHARACTERS) for _ in range(4))
    day = f"{now or datetime.now(UTC):%Y-%m-%d}"
    return "-".join([day, *(word[:20] for word in words), end])


def edited(change: FileChange, before: str | None) -> str:
    """Return the text of a file after `change`."""
    if change.content is not None:
        return change.content
    if before is None:
        raise EngineError(f"{change.path} does not exist: use content to create it")
    text = before
    for edit in change.edits or []:
        matches = text.count(edit.old)
        if matches != 1:
            reason = "was not found" if matches == 0 else "occurs more than once"
            raise EngineError(f"{change.path}: the text to replace {reason}: {edit.old[:80]!r}")
        text = text.replace(edit.old, edit.new)
    return text
