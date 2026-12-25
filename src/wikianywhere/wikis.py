"""Keep several wikis apart on one server.

Each `Wiki` has its own engine, reader and pending previews, and a tool works on exactly one
of them. Only a search may look into all, so that Claude can find the wiki that a question
is about.
"""

import inspect
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from itertools import chain, zip_longest
from typing import Annotated, Any, Literal

from pydantic import Field

from wikianywhere.engines.base import (
    Change,
    Engine,
    EngineError,
    Finding,
    Found,
    Passage,
    Plan,
    Receipt,
)
from wikianywhere.previews import Preview, Previews
from wikianywhere.vault import Vault, VaultPathError

PARAMETER = "wiki"
MAX_PARALLEL_SEARCHES = 2  # A small NAS has two cores.


class Wiki:
    """One folder, its engine, and the limits that hold whatever the engine does."""

    def __init__(
        self,
        engine: Engine,
        *,
        folders: Sequence[str] | None = None,
        name: str = "wiki",
        previews: Previews | None = None,
    ) -> None:
        """Serve the wiki of `engine` under `name`, and share only `folders`."""
        self.name = name
        self.engine = engine
        self.vault = Vault(engine.wiki, folders=folders or engine.folders)
        self._previews = previews or Previews(engine)

    def search(self, query: str, limit: int) -> Found:
        """Search, and leave out what clients may not read."""
        found = self.engine.search(query, limit)
        return Found(
            [passage for passage in found.pages if self._visible(passage.path)],
            [passage for passage in found.sources if self._visible(passage.path)],
        )

    def check(self) -> list[Finding]:
        """Check the health, and leave out what clients may not read."""
        return [
            finding
            for finding in self.engine.check()
            if finding.path.split("/")[0] not in self.engine.folders or self._visible(finding.path)
        ]

    def preview(self, change: Change) -> Preview:
        """Plan a change and hold it."""
        return self.hold(self.engine.plan(change))

    def hold(self, plan: Plan) -> Preview:
        """Hold a plan, unless it touches something that clients may not."""
        for file in plan.files:
            if file.action != "unchanged" and not self._allowed(file.path, self.engine.writable):
                raise EngineError(f"{file.path} can't be changed")
            if file.source and not self._allowed(file.source, self.engine.folders):
                raise EngineError(f"{file.source} can't be used")
        return self._previews.hold(plan)

    def apply(self, change_id: str) -> Receipt:
        """Apply a held plan."""
        return self._previews.apply(change_id)

    def _allowed(self, path: str, folders: Sequence[str]) -> bool:
        parts = path.split("/")
        if parts[0] not in folders or not all(parts) or not {".", ".."}.isdisjoint(parts):
            return False
        return parts[0] not in self.engine.folders or self._visible(path)

    def _visible(self, path: str) -> bool:
        try:
            self.vault.check(path)
        except VaultPathError:
            return False
        return True


# Types that tools return can't use slots: the SDK reads defaults from class attributes.
@dataclass(frozen=True)
class FoundPassage(Passage):
    """A ranked piece of one page, and the wiki that holds it."""

    wiki: str = ""


@dataclass(frozen=True)
class Results(Found):
    """The best passages of one wiki."""

    cut: str | None = None


@dataclass(frozen=True)
class ResultsEverywhere:
    """The best passages of several wikis."""

    pages: list[FoundPassage]
    sources: list[FoundPassage] = field(default_factory=list)
    cut: str | None = None


def by_name(wikis: Sequence[Wiki]) -> dict[str, Wiki]:
    """Index the wikis by name. Two of the same name would be impossible to tell apart."""
    named = {wiki.name: wiki for wiki in wikis}
    if not wikis or len(named) != len(wikis):
        raise ValueError(f"wikis need different names: {', '.join(wiki.name for wiki in wikis)}")
    return named


def search_all(wikis: Sequence[Wiki], text: str, *, limit: int) -> ResultsEverywhere:
    """Return the best passage of each wiki, then the second best, and so on.

    Scores depend on the other pages of a wiki, so between wikis they are only a hint. They
    order the passages of the same rank, and never push a wiki out of the results.
    Every wiki with a match appears at least once, even if that exceeds `limit`.
    """
    with ThreadPoolExecutor(MAX_PARALLEL_SEARCHES) as pool:
        found = list(pool.map(lambda wiki: wiki.search(text, limit), wikis))
    names = [wiki.name for wiki in wikis]
    return ResultsEverywhere(
        _merge([(name, result.pages) for name, result in zip(names, found, strict=True)], limit),
        _merge([(name, result.sources) for name, result in zip(names, found, strict=True)], limit),
    )


def _merge(results: Sequence[tuple[str, list[Passage]]], limit: int) -> list[FoundPassage]:
    ranked = [
        [FoundPassage(p.path, p.text, p.score, p.heading, name) for p in passages]
        for name, passages in results
        if passages
    ]
    rounds = ([p for p in places if p is not None] for places in zip_longest(*ranked))
    found = list(chain.from_iterable(sorted(r, key=lambda p: -p.score) for r in rounds))
    return found[: max(limit, len(ranked))]


def shorten[P: Passage](passages: Sequence[P], budget: int) -> tuple[list[P], int, bool]:
    """Keep the passages that fit. Return them, the room that is left, and whether text is gone."""
    kept: list[P] = []
    for passage in passages:
        if budget <= 0:
            return kept, 0, True
        kept.append(replace(passage, text=passage.text[:budget]))
        budget -= len(passage.text)
    return kept, max(budget, 0), budget < 0


def for_each_wiki(
    function: Callable[..., Any], wikis: Mapping[str, Wiki], description: str
) -> Callable[..., Any]:
    """Turn a function that takes a `Wiki` into a tool that takes the name of one.

    With a single wiki there is nothing to choose, so the tool has no such parameter.
    """
    signature = inspect.signature(function)
    others = [item for name, item in signature.parameters.items() if name != PARAMETER]
    only = next(iter(wikis.values())) if len(wikis) == 1 else None

    def tool(**arguments: Any) -> Any:
        wiki = only or wikis[arguments.pop(PARAMETER)]
        return function(wiki=wiki, **arguments)

    if only is None:
        names: Any = Literal[tuple(wikis)]
        choice = Annotated[names, Field(description=description)]
        others.insert(
            0, inspect.Parameter(PARAMETER, inspect.Parameter.KEYWORD_ONLY, annotation=choice)
        )
    parameters = [item.replace(kind=inspect.Parameter.KEYWORD_ONLY) for item in others]
    tool.__name__, tool.__doc__ = function.__name__, function.__doc__
    tool.__annotations__ = {item.name: item.annotation for item in parameters}
    tool.__annotations__["return"] = signature.return_annotation
    vars(tool)["__signature__"] = signature.replace(parameters=parameters)
    return tool
