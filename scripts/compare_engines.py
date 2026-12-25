#!/usr/bin/env python3
"""Do the same work with several engines, through the MCP tools, and compare the time.

    uv run scripts/compare_engines.py
    uv run scripts/compare_engines.py --engine plain --pages 1000

It works in temporary folders and removes them. Give `--folder` to test another disk.
"""

import argparse
import asyncio
import os
import random
import statistics
import sys
import tempfile
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from contextlib import closing
from pathlib import Path
from typing import Any

from mcp import Client

from wikianywhere.engines import load
from wikianywhere.server import build_server
from wikianywhere.wikis import Wiki

ENGINES = ("plain", "claude-obsidian")
LETTERS = "abcdefghilmnoprstu"
VOCABULARY = 5000


class Text:
    """Pages of invented words, the same ones each time."""

    def __init__(self) -> None:
        """Invent the words."""
        self._random = random.Random(1)  # noqa: S311 - not a secret
        self._words = ["".join(self._some(LETTERS, 4, 9)) for _ in range(VOCABULARY)]

    def page(self, title: str) -> str:
        """Return a page of about 700 words."""
        sections = "\n\n".join(
            f"## {' '.join(self._some(self._words, 2, 4))}\n\n"
            f"{' '.join(self._some(self._words, 100, 180))}."
            for _ in range(5)
        )
        head = f"---\ntype: concept\ntitle: {title}\nsummary: About {title}\n---\n\n# {title}"
        return f"{head}\n\n{sections}\n"

    def query(self) -> str:
        """Return three words."""
        return " ".join(self._some(self._words, 3, 3))

    def _some(self, choices: Any, low: int, high: int) -> list[str]:
        return self._random.choices(choices, k=self._random.randint(low, high))


async def measure(name: str, folder: Path, pages: int, repeat: int) -> dict[str, float]:
    """Return the median seconds of each task."""
    engine = load(name)(folder / "wiki", folder / "state")
    engine.create()
    text = Text()
    for number in range(pages):
        (folder / f"wiki/wiki/Page {number}.md").write_text(text.page(f"Page {number}"), "utf-8")
    times: dict[str, list[float]] = defaultdict(list)

    async def timed[T](task: str, work: Awaitable[T]) -> T:
        start = time.perf_counter()
        result = await work
        times[task].append(time.perf_counter() - start)
        return result

    # Close it, or it writes into the folder again after that is removed.
    with closing(engine):
        async with Client(build_server(Wiki(engine))) as client:

            async def call(tool: str, **arguments: Any) -> Any:
                result = await client.call_tool(tool, arguments)
                if result.is_error:
                    raise RuntimeError(f"{tool}: {result.content}")
                return result.structured_content

            async def save(count: int, turn: int) -> None:
                files = [
                    {"path": f"wiki/{title}.md", "content": text.page(title)}
                    for title in (f"New {count} {turn} {number}" for number in range(count))
                ]
                change = {"title": f"Save {count} {turn}", "note": "Test.", "files": files}
                kind = f"{count} page{'s' if count > 1 else ''}"
                preview = await timed(f"Preview {kind}", call("preview_change", change=change))
                if not preview["ready"]:
                    raise RuntimeError(f"{name} refuses the change: {preview['problems']}")
                await timed(f"Save {kind}", call("apply_change", change_id=preview["change_id"]))

            await timed("First search of all", call("search_wiki", query=text.query()))
            for turn in range(repeat):
                for count in (1, 5):
                    await save(count, turn)
                    await timed(
                        "First search after a save", call("search_wiki", query=text.query())
                    )
                await timed("Search", call("search_wiki", query=text.query()))
                await timed("Open", call("open_wiki"))
                await timed("Check", call("check_wiki"))
    return {task: statistics.median(values) for task, values in times.items()}


def table(results: dict[str, dict[str, float]], pages: int) -> str:
    """Return a Markdown table."""
    rows = [
        f"| {pages} pages, in seconds | {' | '.join(results)} |",
        "| --- |" + " --- |" * len(results),
    ]
    for task in next(iter(results.values())):
        rows.append(f"| {task} | {' | '.join(f'{r[task]:.3f}' for r in results.values())} |")
    return "\n".join(rows)


def main() -> None:
    """Compare the engines and print the table."""
    parser = argparse.ArgumentParser(description=str(__doc__).partition("\n")[0])
    parser.add_argument("--engine", action="append", help="repeat it to compare several")
    parser.add_argument("--pages", type=int, default=30)
    parser.add_argument("--repeat", type=int, default=3, help="each number is the median")
    parser.add_argument("--folder", type=Path, help="where to make the temporary folders")
    options = parser.parse_args()
    results = {}
    for name in options.engine or ENGINES:
        print(f"Trying {name}…", file=sys.stderr)
        with tempfile.TemporaryDirectory(dir=options.folder) as folder:
            os.sync()  # So that nobody else's writes count.
            work: Callable[..., Any] = measure
            results[name] = asyncio.run(work(name, Path(folder), options.pages, options.repeat))
    print(table(results, options.pages))


if __name__ == "__main__":
    main()
