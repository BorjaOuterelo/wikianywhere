"""Operations beyond save and ingest, used the way the skills use them."""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from tests.conftest import wiki_of
from wikianywhere.engines.claude_obsidian.core import Core
from wikianywhere.server import build_server

pytestmark = pytest.mark.anyio

NODE = {"id": "a", "type": "text", "text": "Hi", "x": 0, "y": 0, "width": 100, "height": 60}


@pytest.fixture
async def client(core: Core, vault: Path) -> AsyncIterator[Client]:
    async with Client(build_server(wiki_of(vault))) as connected:
        yield connected


async def call(client: Client, tool: str, **arguments: Any) -> Any:
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    return result.structured_content


async def failure(client: Client, tool: str, **arguments: Any) -> str:
    result = await client.call_tool(tool, arguments)
    assert result.is_error
    return str(result.content)


async def write(client: Client, operation: str, path: str, content: str, **extra: Any) -> Any:
    change = {"operation": operation, "title": "Test", "files": [], **extra}
    change["files"] = [{"path": path, "content": content}]
    preview = await call(client, "preview_change", change=change)
    assert preview["ready"], preview
    return await call(client, "apply_change", change_id=preview["change_id"])


@pytest.mark.parametrize(
    ("operation", "path", "content"),
    [
        ("canvas", "wiki/canvases/main.canvas", json.dumps({"nodes": [NODE], "edges": []})),
        ("base", "wiki/Reading.base", "views:\n  - type: table\n    name: All\n"),
        ("markdown", "wiki/concepts/Tea.md", "# Tea\n"),
        ("autoresearch", ".raw/2026-01-31-tea.md", "Tea is a drink.\n"),
    ],
)
async def test_each_operation_writes_its_kind_of_file(
    client: Client, vault: Path, operation: str, path: str, content: str
) -> None:
    receipt = await write(client, operation, path, content)

    assert receipt["paths"] == [path]
    assert (vault / path).read_text() == content


async def test_a_broken_canvas_is_refused(client: Client) -> None:
    board = json.dumps({"nodes": [NODE, NODE], "edges": []})
    change = {
        "operation": "canvas",
        "title": "Board",
        "files": [{"path": "wiki/canvases/main.canvas", "content": board}],
    }

    assert "id" in (await failure(client, "preview_change", change=change)).lower()


async def test_an_operation_stays_in_its_folder(client: Client) -> None:
    change = {
        "operation": "canvas",
        "title": "Board",
        "files": [{"path": "wiki/Tea.md", "content": "# Tea\n"}],
    }

    assert "wiki/canvases/" in await failure(client, "preview_change", change=change)


async def test_a_fold_adds_a_page_an_index_link_and_a_log_entry(
    client: Client, vault: Path
) -> None:
    path = "wiki/folds/fold-k0-from-2026-01-01-to-2026-01-01-n1.md"
    last = (vault / "wiki/index.md").read_text().rstrip().splitlines()[-1]
    index = {"path": "wiki/index.md", "edits": [{"old": last, "new": f"{last}\n\n[[{path}]]"}]}
    change = {
        "operation": "fold",
        "files": [{"path": path, "content": "# Fold\n"}, index],
        "title": "Fold",
        "note": "One.",
    }

    preview = await call(client, "preview_change", change=change)
    receipt = await call(client, "apply_change", change_id=preview["change_id"])

    assert receipt["paths"] == [path, "wiki/index.md", "wiki/log.md"]
    assert "] fold | Fold" in (vault / "wiki/log.md").read_text()


async def test_the_mode_changes_after_a_preview(client: Client, vault: Path) -> None:
    preview = await call(client, "preview_mode", mode="para")
    assert [file["path"] for file in preview["files"]] == [".vault-meta/mode.json"]
    overview = await call(client, "open_wiki")
    assert "Filing mode: generic." in overview["rules"]

    await call(client, "apply_change", change_id=preview["change_id"])

    overview = await call(client, "open_wiki")
    assert "Filing mode: para." in overview["rules"]


async def test_suggested_paths_follow_the_mode(client: Client) -> None:
    before = await call(client, "suggest_path", kind="concept", title="My Idea")
    preview = await call(client, "preview_mode", mode="lyt")
    await call(client, "apply_change", change_id=preview["change_id"])
    after = await call(client, "suggest_path", kind="concept", title="My Idea")

    assert before == {"result": "wiki/concepts/My Idea.md"}
    assert after == {"result": "wiki/notes/My-Idea.md"}


async def test_a_title_can_not_be_an_option(client: Client) -> None:
    result = await call(client, "suggest_path", kind="concept", title="--mode para")

    assert result["result"].startswith("wiki/concepts/")


async def test_capture_keeps_the_exact_bytes(client: Client, vault: Path) -> None:
    data = b"%PDF-1.7\n\xff\x00"
    (vault / "inbox/paper.pdf").write_bytes(data)

    preview = await call(client, "preview_capture", paths=["inbox/paper.pdf"])
    [file] = preview["files"]
    assert file["source"] == "inbox/paper.pdf"
    await call(client, "apply_change", change_id=preview["change_id"])

    assert (vault / file["path"]).read_bytes() == data
    assert (vault / "inbox/paper.pdf").exists()


async def test_capturing_the_same_file_twice_changes_nothing(client: Client, vault: Path) -> None:
    (vault / "inbox/a.md").write_text("Same.")
    first = await call(client, "preview_capture", paths=["inbox/a.md"])
    await call(client, "apply_change", change_id=first["change_id"])

    second = await call(client, "preview_capture", paths=["inbox/a.md"])

    assert second["files"][0]["action"] == "unchanged"
    assert not second["ready"]


@pytest.mark.parametrize(
    "path", ["wiki/index.md", "../secret", "inbox/../wiki/index.md", "/etc/passwd"]
)
async def test_only_the_inbox_can_be_captured(client: Client, path: str) -> None:
    await failure(client, "preview_capture", paths=[path])


async def test_a_captured_file_that_changed_is_refused(client: Client, vault: Path) -> None:
    (vault / "inbox/a.md").write_text("Before.")
    preview = await call(client, "preview_capture", paths=["inbox/a.md"])
    (vault / "inbox/a.md").write_text("After.")

    await failure(client, "apply_change", change_id=preview["change_id"])

    assert not (vault / ".raw/captured").exists()


async def test_lint_can_look_at_another_date(client: Client) -> None:
    assert await call(client, "lint_wiki", as_of="2030-01-01")


async def test_setting_the_same_mode_again_keeps_the_mode(client: Client) -> None:
    for _ in range(2):
        preview = await call(client, "preview_mode", mode="para")
        if preview["ready"]:
            await call(client, "apply_change", change_id=preview["change_id"])

    overview = await call(client, "open_wiki")
    assert "Filing mode: para." in overview["rules"]


async def test_a_path_can_be_suggested_for_a_mode_before_switching(client: Client) -> None:
    result = await call(client, "suggest_path", kind="concept", title="Tea", mode="lyt")

    assert result == {"result": "wiki/notes/Tea.md"}
    overview = await call(client, "open_wiki")
    assert "Filing mode: generic." in overview["rules"]


async def test_lint_can_leave_out_a_folder(client: Client, vault: Path) -> None:
    (vault / "wiki/drafts").mkdir()
    (vault / "wiki/drafts/Tea.md").write_text("[[Missing]]\n")

    everything = await call(client, "lint_wiki")
    scoped = await call(client, "lint_wiki", exclude=["wiki/drafts/*"])

    assert "wiki/drafts/Tea.md" in str(everything)
    assert "wiki/drafts/Tea.md" not in str(scoped)


async def test_lint_can_check_the_values_of_properties(client: Client, vault: Path) -> None:
    page = "---\ntype: nonsense\ntitle: T\nstatus: seed\ncreated: 2026-01-01\n"
    (vault / "wiki/Tea.md").write_text(page + "updated: 2026-01-01\ntags: [a]\n---\n# Tea\n")

    normal = await call(client, "lint_wiki")
    strict = await call(client, "lint_wiki", strict_properties=True)

    assert strict["issues"] > normal["issues"]


async def test_repeating_an_apply_gives_the_same_receipt(client: Client, vault: Path) -> None:
    """A reply can get lost on the way to a phone, and the app then asks again."""
    change = {"title": "Tea", "files": [{"path": "wiki/Tea.md", "content": "# Tea\n"}]}
    approval = (await call(client, "preview_change", change=change))["change_id"]
    first = await call(client, "apply_change", change_id=approval)
    (vault / "wiki/Tea.md").write_text("# Edited since\n")

    second = await call(client, "apply_change", change_id=approval)

    assert second == first
    assert (vault / "wiki/Tea.md").read_text() == "# Edited since\n"
