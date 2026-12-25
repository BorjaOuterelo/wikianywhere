"""The comparison script works, and a save waits for the disk only once."""

import os
import re
import runpy
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from mcp import Client

from tests.test_server import call
from wikianywhere.engines.plain import PlainEngine
from wikianywhere.server import build_server
from wikianywhere.wikis import Wiki

SCRIPT = Path(__file__).parents[1] / "scripts/compare_engines.py"


def test_every_task_is_measured_for_both_engines(tmp_path: Path) -> None:
    options = ["--pages", "3", "--repeat", "1", "--folder", str(tmp_path)]

    done = subprocess.run(  # noqa: S603 - our own script
        [sys.executable, SCRIPT, *options], capture_output=True, text=True, check=True
    )

    head, _, *rows = done.stdout.splitlines()
    assert head == "| 3 pages, in seconds | plain | claude-obsidian |"
    assert len(rows) == 9
    assert all(re.fullmatch(r"\| [^|]+ \| \d+\.\d{3} \| \d+\.\d{3} \|", row) for row in rows)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.anyio
async def test_nothing_waits_to_write_into_a_folder_that_is_gone(tmp_path: Path) -> None:
    earlier = set(threading.enumerate())

    await runpy.run_path(str(SCRIPT))["measure"]("plain", tmp_path, 3, 1)

    late = [
        thread
        for thread in threading.enumerate()
        if isinstance(thread, threading.Timer) and not thread.finished.is_set()
    ]
    assert set(late) <= earlier


@pytest.mark.anyio
async def test_a_save_waits_for_the_disk_once_through_the_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once for the record of the change and once for its folder, however many pages change."""
    engine = PlainEngine(tmp_path / "wiki", tmp_path / "state")
    engine.create()
    files = [
        {"path": f"wiki/{n}.md", "content": f"---\nsummary: Page {n}\n---\n"} for n in range(20)
    ]
    waits: list[int] = []
    real = os.fsync

    def fsync(descriptor: int) -> None:
        # Earlier tests may still be settling their changes in the background.
        if not isinstance(threading.current_thread(), threading.Timer):
            waits.append(descriptor)
        real(descriptor)

    async with Client(build_server(Wiki(engine))) as client:
        preview = await call(client, "preview_change", change={"title": "Many", "files": files})
        monkeypatch.setattr(os, "fsync", fsync)
        await call(client, "apply_change", change_id=preview["change_id"])

    assert len(waits) == 2
