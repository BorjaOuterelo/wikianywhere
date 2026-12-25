from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp.extensions.skills.client import SkillsClientExtension

from wikianywhere.engines.claude_obsidian.core import Core
from wikianywhere.engines.claude_obsidian.skills import SKILL_NAMES
from wikianywhere.server import TOOL_NAMES, build_server
from wikianywhere.vault import Vault
from wikianywhere.wikis import Wiki

pytestmark = pytest.mark.anyio


@pytest.fixture
async def client(core: Core, vault: Path) -> AsyncIterator[Client]:
    server = build_server(Wiki(core, Vault(vault)))
    async with Client(server, extensions=[SkillsClientExtension()]) as connected:
        yield connected


async def call(client: Client, tool: str, **arguments: Any) -> Any:
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    return result.structured_content


async def failure(client: Client, tool: str, **arguments: Any) -> str:
    result = await client.call_tool(tool, arguments)
    assert result.is_error
    return str(result.content)


def tea() -> dict[str, Any]:
    return {
        "operation": "save",
        "files": [
            {
                "path": "wiki/concepts/Tea.md",
                "content": "---\ntype: concept\n---\n\n# Tea\n\nHot.\n",
            },
            {
                "path": "wiki/index.md",
                "edits": [{"old": "- No concepts indexed yet.", "new": "- [[wiki/concepts/Tea]]"}],
            },
            {
                "path": "wiki/hot.md",
                "edits": [
                    {"old": "- No facts recorded.", "new": "- [[wiki/concepts/Tea]] is hot."}
                ],
            },
        ],
        "log": {"title": "Tea", "body": "Saved a note."},
    }


async def test_tools_are_listed_with_honest_annotations(client: Client) -> None:
    tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    assert set(tools) == set(TOOL_NAMES)
    for name, tool in tools.items():
        assert tool.description
        assert tool.annotations
        assert tool.annotations.read_only_hint is (name != "apply_change")


async def test_overview_orients_a_new_chat_in_one_call(client: Client) -> None:
    overview = await call(client, "wiki_overview")

    assert "# Recent Context" in overview["hot"]["text"]
    assert "# Wiki Index" in overview["index"]["text"]
    assert overview["mode"] == "generic"
    assert overview["healthy"] is True


async def test_a_change_goes_from_preview_to_search_result(client: Client, vault: Path) -> None:
    preview = await call(client, "preview_change", change=tea())
    assert preview["ready"], preview
    assert not (vault / "wiki/concepts/Tea.md").exists()

    await call(client, "apply_change", approval_sha256=preview["approval_sha256"])
    found = await call(client, "search_wiki", query="tea hot")

    assert "wiki/concepts/Tea.md" in [item["path"] for item in found["result"]]


async def test_read_notes_reports_each_path_separately(client: Client) -> None:
    result = await call(client, "read_notes", paths=["wiki/index.md", "wiki/nope.md", "../x"])
    found, missing, refused = result["result"]

    assert len(found["sha256"]) == 64
    assert "does not exist" in missing["error"]
    assert "not a visible path" in refused["error"]


async def test_long_notes_can_be_read_in_parts(client: Client, vault: Path) -> None:
    body = "".join(f"line {number}\n" for number in range(20_000))
    (vault / "wiki/long.md").write_text(body)

    [first] = (await call(client, "read_notes", paths=["wiki/long.md"]))["result"]
    text, offset = first["text"], first["next_offset"]
    while offset is not None:
        [part] = (await call(client, "read_notes", paths=["wiki/long.md"], offset=offset))["result"]
        text, offset = text + part["text"], part["next_offset"]

    assert text == body


async def test_list_notes_includes_the_inbox(client: Client, vault: Path) -> None:
    (vault / "inbox/article.md").write_text("read me")

    listing = await call(client, "list_notes", folder="inbox")

    assert [entry["path"] for entry in listing["entries"]] == ["inbox/article.md"]


async def test_lint_leaves_out_empty_categories(client: Client, vault: Path) -> None:
    (vault / "wiki/orphan.md").write_text("# Orphan\n\n[[Nowhere]]\n")

    report = await call(client, "lint_wiki")

    assert report["issues"] > 0
    assert "dead_links" in report["findings"]
    assert all(report["findings"].values())


async def test_errors_tell_the_model_what_to_do(client: Client, vault: Path) -> None:
    preview = await call(client, "preview_change", change=tea())
    (vault / "wiki/index.md").write_text("# Changed\n")

    message = await failure(client, "apply_change", approval_sha256=preview["approval_sha256"])

    assert "read the files again" in message
    assert str(vault) not in message


async def test_invalid_changes_are_explained(client: Client) -> None:
    change = {**tea(), "log": None}

    assert "log entry is required" in await failure(client, "preview_change", change=change)


async def test_skills_are_served_and_verified(client: Client) -> None:
    api = client.extension(SkillsClientExtension)

    skills = {skill.name: skill for skill in (await api.list_skills()).skills}

    assert set(skills) == set(SKILL_NAMES)
    for skill in skills.values():
        assert (await api.read_file(skill, "SKILL.md")).text


async def test_chats_without_skill_support_can_read_the_same_text(client: Client) -> None:
    api = client.extension(SkillsClientExtension)
    [skill] = [s for s in (await api.list_skills()).skills if s.name == "wiki-ingest"]

    workflow = await client.call_tool("get_workflow", {"name": "wiki-ingest"})

    assert (await api.read_file(skill, "SKILL.md")).text == workflow.content[0].text  # type: ignore[union-attr]
