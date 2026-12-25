"""Several wikis on one server behave like separate vaults of claude-obsidian."""

import shutil
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from tests.test_server import call, failure, tea
from wikianywhere.engines.claude_obsidian.core import Core
from wikianywhere.server import TOOL_NAMES, build_server
from wikianywhere.vault import Vault
from wikianywhere.wikis import Wiki

pytestmark = pytest.mark.anyio

NAMES = ("bikes", "finances")
WITHOUT_A_WIKI = {"get_workflow"}


def write(root: Path, wiki: str, name: str, body: str) -> None:
    page = root / wiki / "wiki/concepts" / f"{name}.md"
    page.parent.mkdir(exist_ok=True)
    page.write_text(f"---\ntype: concept\ntitle: {name}\n---\n\n# {name}\n\n{body}\n")


def files(vault: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(vault)): path.read_bytes()
        for path in vault.rglob("*")
        if path.is_file()
    }


@pytest.fixture
def root(seed_vault: Path, tmp_path: Path) -> Path:
    for name in NAMES:
        shutil.copytree(seed_vault, tmp_path / "wikis" / name)
    return tmp_path / "wikis"


@pytest.fixture
async def client(root: Path) -> AsyncIterator[Client]:
    wikis = [Wiki(Core(root / name), Vault(root / name), name=name) for name in NAMES]
    async with Client(build_server(*wikis)) as connected:
        yield connected


async def test_every_tool_asks_which_wiki(client: Client) -> None:
    tools = {tool.name: tool.input_schema for tool in (await client.list_tools()).tools}

    assert set(tools) == set(TOOL_NAMES)
    for name in set(tools) - WITHOUT_A_WIKI:
        assert "wiki" in tools[name]["properties"], name
        assert ("wiki" in tools[name]["required"]) is (name != "search_wiki"), name
    assert tools["read_notes"]["properties"]["wiki"]["enum"] == list(NAMES)
    assert "wiki" not in tools["get_workflow"]["properties"]


async def test_one_wiki_needs_no_choice(core: Core, vault: Path) -> None:
    async with Client(build_server(Wiki(core, Vault(vault), name="only"))) as client:
        tools = (await client.list_tools()).tools
        found = await call(client, "search_wiki", query="wiki")

        assert all("wiki" not in tool.input_schema["properties"] for tool in tools)
        assert all("wiki" not in passage for passage in found["result"])
        assert "only" not in str(client.instructions)


async def test_the_instructions_name_the_wikis(client: Client) -> None:
    assert "bikes, finances" in str(client.instructions)


async def test_a_change_touches_only_its_own_wiki(client: Client, root: Path) -> None:
    before = files(root / "finances")
    preview = await call(client, "preview_change", wiki="bikes", change=tea())
    await call(client, "apply_change", wiki="bikes", approval_sha256=preview["approval_sha256"])

    assert (root / "bikes/wiki/concepts/Tea.md").is_file()
    assert files(root / "finances") == before


async def test_an_approval_is_worthless_in_another_wiki(client: Client, root: Path) -> None:
    before = files(root / "finances")
    preview = await call(client, "preview_change", wiki="bikes", change=tea())
    approval = preview["approval_sha256"]

    message = await failure(client, "apply_change", wiki="finances", approval_sha256=approval)

    assert "no such preview" in message
    assert files(root / "finances") == before
    await call(client, "apply_change", wiki="bikes", approval_sha256=approval)


async def test_notes_of_another_wiki_are_out_of_reach(client: Client, root: Path) -> None:
    write(root, "finances", "Rent", "Paid monthly.")

    for path in ("wiki/concepts/Rent.md", "../finances/wiki/concepts/Rent.md"):
        read = await call(client, "read_notes", wiki="bikes", paths=[path])
        assert read["result"][0]["error"]
    listing = await call(client, "list_notes", wiki="bikes", folder="wiki")

    assert "wiki/concepts/Rent.md" not in [entry["path"] for entry in listing["entries"]]


async def test_a_link_into_another_wiki_is_broken(client: Client, root: Path) -> None:
    write(root, "finances", "Rent", "Paid monthly.")
    write(root, "bikes", "Shed", "See [[Rent]].")

    report = await call(client, "lint_wiki", wiki="bikes")

    assert "Rent" in str(report["findings"]["dead_links"])


async def test_each_wiki_keeps_its_own_filing_mode(client: Client) -> None:
    preview = await call(client, "preview_mode", wiki="bikes", mode="para")
    await call(client, "apply_change", wiki="bikes", approval_sha256=preview["approval_sha256"])

    modes = [(await call(client, "wiki_overview", wiki=name))["mode"] for name in NAMES]

    assert modes == ["para", "generic"]


async def test_a_search_in_one_wiki_stays_there(client: Client, root: Path) -> None:
    write(root, "bikes", "Pads", "Brake pads wear out.")
    write(root, "finances", "Costs", "Brake pads are expensive.")

    found = await call(client, "search_wiki", wiki="bikes", query="brake pads")

    assert {passage["wiki"] for passage in found["result"]} == {"bikes"}


async def test_a_search_everywhere_says_where_each_passage_is(client: Client, root: Path) -> None:
    write(root, "bikes", "Pads", "Brake pads wear out.")
    write(root, "finances", "Rent", "Paid monthly.")

    pads = await call(client, "search_wiki", query="brake pads")
    rent = await call(client, "search_wiki", query="paid monthly")

    assert best(pads) == ("bikes", "wiki/concepts/Pads.md")
    assert best(rent) == ("finances", "wiki/concepts/Rent.md")


async def test_the_stronger_match_comes_first_whatever_the_order_of_the_wikis(
    client: Client, root: Path
) -> None:
    write(root, "finances", "Tea", "Tea is served hot.")

    # The empty wiki matches too: "hot" is in the pages that every new wiki has.
    found = await call(client, "search_wiki", query="tea hot")

    assert best(found) == ("finances", "wiki/concepts/Tea.md")
    assert {passage["wiki"] for passage in found["result"]} == set(NAMES)


async def test_a_busy_wiki_does_not_hide_the_others(client: Client, root: Path) -> None:
    for number in range(6):
        write(root, "bikes", f"Pads {number}", "Brake pads, brake pads, brake pads.")
    write(root, "finances", "Costs", "New brake pads cost 20 euros, and rent is due monthly.")

    found = (await call(client, "search_wiki", query="brake pads", limit=3))["result"]

    assert len(found) == 3
    assert {passage["wiki"] for passage in found} == set(NAMES)


async def test_every_wiki_with_a_match_is_shown_whatever_the_limit(
    client: Client, root: Path
) -> None:
    write(root, "bikes", "Pads", "Brake pads wear out.")
    write(root, "finances", "Costs", "Brake pads are expensive.")

    found = (await call(client, "search_wiki", query="brake pads", limit=1))["result"]

    assert {passage["wiki"] for passage in found} == set(NAMES)


async def test_an_unknown_wiki_is_refused(client: Client) -> None:
    message = await failure(client, "wiki_overview", wiki="cooking")

    assert "bikes" in message


async def test_names_must_differ(root: Path) -> None:
    wiki = Wiki(Core(root / "bikes"), Vault(root / "bikes"), name="bikes")

    with pytest.raises(ValueError, match="bikes"):
        build_server(wiki, wiki)


def best(found: dict[str, Any]) -> tuple[str, str]:
    passage = found["result"][0]
    return passage["wiki"], passage["path"]
