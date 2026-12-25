"""Saves, searches and index updates wait for each other, and none of them waits in vain."""

import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import pytest
from mcp import Client

from tests.conftest import wiki_of
from tests.test_server import call, failure, tea
from wikianywhere.engines.base import FileChange
from wikianywhere.engines.claude_obsidian import ClaudeObsidianEngine
from wikianywhere.engines.claude_obsidian.changes import ChangeRequest, Changes
from wikianywhere.engines.claude_obsidian.core import Core, VaultBusyError
from wikianywhere.engines.claude_obsidian.search import Search
from wikianywhere.server import build_server
from wikianywhere.vault import Vault

SLOW = 0.5


def page(name: str) -> ChangeRequest:
    path = f"wiki/concepts/{name}.md"
    content = f"---\ntype: concept\ntitle: {name}\n---\n\n# {name}\n\nAbout {name}.\n"
    return ChangeRequest(title=name, files=[FileChange(path=path, content=content)])


@pytest.fixture
def running(core: Core, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Make each core command that writes slow, and record how many run at the same time."""
    counts: list[int] = []
    active = 0
    guard = threading.Lock()
    original = core._python

    def slow(arguments: list[str], *, stdin: str = "") -> str:
        nonlocal active
        writes = {"apply", "build", "--all"} & set(arguments)
        if not writes:
            return original(arguments, stdin=stdin)
        with guard:
            active += 1
            counts.append(active)
        try:
            time.sleep(SLOW)
            return original(arguments, stdin=stdin)
        finally:
            with guard:
                active -= 1

    monkeypatch.setattr(core, "_python", slow)
    return counts


def test_changes_wait_for_each_other(core: Core, vault: Path, running: list[int]) -> None:
    changes = Changes(core, Vault(vault))
    approvals = [changes.plan(page(name)) for name in ("A", "B", "C")]

    with ThreadPoolExecutor() as pool:
        receipts = list(pool.map(changes.apply, approvals))

    assert len(receipts) == 3
    assert max(running) == 1


def test_a_search_waits_for_a_change(core: Core, vault: Path, running: list[int]) -> None:
    changes, search = Changes(core, Vault(vault)), Search(core)
    approval = changes.plan(page("Matcha"))

    with ThreadPoolExecutor() as pool:
        applied = pool.submit(changes.apply, approval)
        while not running:
            time.sleep(0.01)
        found = pool.submit(search.query, "matcha")

        assert applied.result().paths == ["wiki/concepts/Matcha.md"]
        assert found.result()[0].path == "wiki/concepts/Matcha.md"
    assert max(running) == 1


def test_a_search_does_not_wait_for_a_long_queue(core: Core, vault: Path) -> None:
    search = Search(core, max_wait=0.1)
    note = vault / "wiki/concepts/Tea.md"
    note.parent.mkdir(exist_ok=True)
    note.write_text("---\ntype: concept\n---\n\n# Tea\n\nGyokuro.\n")
    search.query("gyokuro")
    (note.parent / "New.md").write_text("---\ntype: concept\n---\n\n# New\n\nSencha.\n")

    with ThreadPoolExecutor() as pool, core.writing:
        known = pool.submit(search.query, "gyokuro").result(timeout=10)
        unknown = pool.submit(search.query, "sencha").result(timeout=10)

    assert known[0].path == "wiki/concepts/Tea.md"
    assert unknown == []
    assert search.query("sencha")[0].path == "wiki/concepts/New.md"


def test_the_first_search_waits_for_an_index(core: Core) -> None:
    search = Search(core, max_wait=0.01)

    with ThreadPoolExecutor() as pool:
        with core.writing:
            found = pool.submit(search.query, "wiki")
            time.sleep(SLOW)
            assert not found.done()
        assert found.result()


def test_searches_run_at_the_same_time(core: Core, monkeypatch: pytest.MonkeyPatch) -> None:
    search = Search(core)
    search.query("wiki")
    together = threading.Barrier(2, timeout=10)
    original = core.script

    def meet(name: str, *arguments: str) -> str:
        together.wait()
        return original(name, *arguments)

    monkeypatch.setattr(core, "script", meet)
    with ThreadPoolExecutor() as pool:
        assert all(pool.map(search.query, ["wiki", "vault"]))


def test_a_passage_that_disappears_is_left_out(core: Core, monkeypatch: pytest.MonkeyPatch) -> None:
    search = Search(core)
    search.query("wiki")
    original = core.script

    def rebuilt_meanwhile(name: str, *arguments: str) -> str:
        output = original(name, *arguments)
        shutil.rmtree(core.vault / ".vault-meta/chunks")
        return output

    monkeypatch.setattr(core, "script", rebuilt_meanwhile)

    assert search.query("wiki") == []


def test_the_index_is_updated_before_anyone_searches(
    core: Core, vault: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    search = Search(core, refresh_delay=0.01)
    note = vault / "wiki/concepts/Tea.md"
    note.parent.mkdir(exist_ok=True)
    note.write_text("---\ntype: concept\n---\n\n# Tea\n\nGyokuro.\n")

    search.refresh_soon()
    wait_until(lambda: search.is_fresh)
    scripts = record_scripts(core, monkeypatch)

    assert search.query("gyokuro")[0].path == "wiki/concepts/Tea.md"
    assert scripts == ["retrieve.py"]


def test_several_changes_cause_one_update(core: Core, monkeypatch: pytest.MonkeyPatch) -> None:
    search = Search(core, refresh_delay=0.2)
    scripts = record_scripts(core, monkeypatch)

    for _ in range(5):
        search.refresh_soon()
    wait_until(lambda: search.is_fresh)
    time.sleep(0.4)

    assert scripts == ["contextual-prefix.py", "bm25-index.py"]


def test_a_failed_update_is_left_to_the_next_search(
    core: Core, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    search = Search(core, refresh_delay=0.01)
    with monkeypatch.context() as broken:
        broken.setattr(core, "timeout", 0.001)
        search.refresh_soon()
        wait_until(lambda: "search index" in caplog.text)

    assert not search.is_fresh
    assert search.query("wiki")


@pytest.mark.anyio
async def test_a_change_updates_the_index(core: Core, vault: Path) -> None:
    wiki = wiki_of(vault, refresh_delay=0.01)
    assert isinstance(wiki.engine, ClaudeObsidianEngine)
    search = wiki.engine.index
    async with Client(build_server(wiki)) as client:
        preview = await call(client, "preview_change", change=tea())
        assert not search.is_fresh
        await call(client, "apply_change", change_id=preview["change_id"])

    wait_until(lambda: search.is_fresh)


@pytest.mark.anyio
async def test_a_busy_wiki_asks_for_the_same_call_again(core: Core, vault: Path) -> None:
    async with Client(build_server(wiki_of(vault))) as client:
        preview = await call(client, "preview_change", change=tea())
        approval = preview["change_id"]
        with lock_held_by_another_program(core):
            message = await failure(client, "apply_change", change_id=approval)
            searching = await failure(client, "search_wiki", query="tea")

        assert "same call again" in message
        assert "preview" not in message
        assert "same call again" in searching
        await call(client, "apply_change", change_id=approval)


def test_a_busy_wiki_has_its_own_error(core: Core) -> None:
    with lock_held_by_another_program(core), pytest.raises(VaultBusyError):
        core.script("bm25-index.py", "build")


def record_scripts(core: Core, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    scripts: list[str] = []
    original = core.script

    def record(name: str, *arguments: str) -> str:
        scripts.append(name)
        return original(name, *arguments)

    monkeypatch.setattr(core, "script", record)
    return scripts


def wait_until(condition: Callable[[], bool], seconds: float = 10) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "this never happened"
        time.sleep(0.02)


@contextmanager
def lock_held_by_another_program(core: Core) -> Iterator[None]:
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "from claude_obsidian.transaction import MutationLock;"
        "from pathlib import Path\n"
        "with MutationLock(Path(sys.argv[2])): print('held', flush=True); sys.stdin.read()"
    )
    command = [sys.executable, "-c", code, str(core.home), str(core.vault)]
    with subprocess.Popen(  # noqa: S603 - fixed program, no shell
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as holder:
        assert holder.stdout
        assert holder.stdout.readline() == "held\n"
        try:
            yield
        finally:
            holder.communicate()
