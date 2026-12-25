"""Use a running server as several Claude chats would. try-image.sh runs this in the container."""

import asyncio
import json
import os
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

SAVES = 4
START_SECONDS = 60


class TrialError(Exception):
    """The server did something that a user would notice."""


@asynccontextmanager
async def connect(url: str, token: str) -> AsyncIterator[Client]:
    """Open a session with a fixed token. Slow disks need patience."""
    headers = {"Authorization": f"Bearer {token}"}
    async with (
        httpx2.AsyncClient(headers=headers, timeout=120) as http,
        Client(streamable_http_client(f"{url}/mcp", http_client=http)) as client,
    ):
        yield client


async def try_server(url: str, token: str) -> None:
    """Save several pages at once, then find each of them."""
    await _wait_until_ready(url)
    async with httpx2.AsyncClient() as http:
        answer = await http.post(f"{url}/mcp")
    if answer.status_code != httpx2.codes.UNAUTHORIZED:
        raise TrialError(f"a stranger got {answer.status_code} instead of 401")
    started = time.monotonic()
    problems = await asyncio.gather(*(_save(url, token, number) for number in range(SAVES)))
    failures = [problem for problem in problems if problem]
    print(f"{SAVES - len(failures)} of {SAVES} saves at the same time: {_since(started)}")
    if failures:
        raise TrialError(f"saving failed: {'; '.join(failures)}")
    missing = await _missing_pages(url, token)
    if missing:
        raise TrialError(f"search did not find {', '.join(missing)}")


async def _wait_until_ready(url: str) -> None:
    deadline = time.monotonic() + START_SECONDS
    async with httpx2.AsyncClient() as http:
        while True:
            try:
                if (await http.get(f"{url}/healthz")).is_success:
                    return
            except httpx2.TransportError:
                pass
            if time.monotonic() > deadline:
                raise TrialError(f"the server did not start in {START_SECONDS} seconds")
            await asyncio.sleep(0.5)


async def _save(url: str, token: str, number: int) -> str | None:
    """Return what went wrong. Raising inside a session would hide it in its task group."""
    title = f"Trial {number}"
    page = f"---\ntype: concept\ntitle: {title}\n---\n\n# {title}\n\nAbout trialword{number}.\n"
    change = {"operation": "markdown", "files": [{"path": _path(number), "content": page}]}
    async with connect(url, token) as client:
        preview = await client.call_tool("preview_change", {"change": change})
        if preview.is_error or not preview.structured_content:
            return str(preview.content)
        approval = {"approval_sha256": preview.structured_content["approval_sha256"]}
        receipt = await client.call_tool("apply_change", approval)
        return str(receipt.content) if receipt.is_error else None


async def _missing_pages(url: str, token: str) -> list[str]:
    missing = []
    async with connect(url, token) as client:
        for number in range(SAVES):
            started = time.monotonic()
            found = await client.call_tool("search_wiki", {"query": f"trialword{number}"})
            print(f"search {number + 1}: {_since(started)}")
            if f'"path":"{_path(number)}"' not in json.dumps(
                found.structured_content, separators=(",", ":")
            ):
                missing.append(_path(number))
    return missing


def _path(number: int) -> str:
    return f"wiki/concepts/trial-{number}.md"


def _since(started: float) -> str:
    return f"{time.monotonic() - started:.1f} s"


if __name__ == "__main__":
    try:
        asyncio.run(try_server("http://127.0.0.1:8765", os.environ["TRY_TOKEN"]))
    except TrialError as error:
        sys.exit(f"FAIL {error}")
