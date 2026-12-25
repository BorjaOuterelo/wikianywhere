"""Keep several wikis apart on one server.

claude-obsidian works on one vault per command. Each `Wiki` therefore has its own core,
reader, search index and pending previews, and a tool works on exactly one of them. Only
a search may look into all, so that Claude can find the wiki that a question is about.
"""

import inspect
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import chain, zip_longest
from typing import Annotated, Any, Literal

from pydantic import Field

from wikianywhere.engines.claude_obsidian.changes import Changes
from wikianywhere.engines.claude_obsidian.core import Core
from wikianywhere.engines.claude_obsidian.search import DEFAULT_LIMIT, Passage, Search
from wikianywhere.vault import Vault

PARAMETER = "wiki"
MAX_PARALLEL_SEARCHES = 2  # A small NAS has two cores.


class Wiki:
    """One vault and everything that belongs to it alone."""

    def __init__(
        self,
        core: Core,
        vault: Vault,
        *,
        name: str = "wiki",
        refresh_delay: float | None = None,
    ) -> None:
        """Serve the vault that `core` and `vault` share, under `name`."""
        self.name = name
        self.core = core
        self.vault = vault
        self.changes = Changes(core, vault)
        self.search = Search(core, refresh_delay=refresh_delay)


# Types that tools return can't use slots: the SDK reads defaults from class attributes.
@dataclass(frozen=True)
class FoundPassage(Passage):
    """A ranked piece of one page, and the wiki that holds it."""

    wiki: str


def by_name(wikis: Sequence[Wiki]) -> dict[str, Wiki]:
    """Index the wikis by name. Two of the same name would be impossible to tell apart."""
    named = {wiki.name: wiki for wiki in wikis}
    if not wikis or len(named) != len(wikis):
        raise ValueError(f"wikis need different names: {', '.join(wiki.name for wiki in wikis)}")
    return named


def search_all(
    wikis: Sequence[Wiki], text: str, *, limit: int = DEFAULT_LIMIT
) -> list[FoundPassage]:
    """Return the best passage of each wiki, then the second best, and so on.

    Scores depend on the other pages of a wiki, so between wikis they are only a hint. They
    order the passages of the same rank, and never push a wiki out of the results.
    Every wiki with a match appears at least once, even if that exceeds `limit`.
    """
    with ThreadPoolExecutor(MAX_PARALLEL_SEARCHES) as pool:
        results = pool.map(lambda wiki: wiki.search.query(text, limit=limit), wikis)
        ranked = [
            [FoundPassage(p.path, p.text, p.score, wiki.name) for p in passages]
            for wiki, passages in zip(wikis, results, strict=True)
        ]
    matching = [passages for passages in ranked if passages]
    rounds = ([p for p in places if p is not None] for places in zip_longest(*matching))
    found = list(chain.from_iterable(sorted(r, key=lambda p: -p.score) for r in rounds))
    return found[: max(limit, len(matching))]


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
