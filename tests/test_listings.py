"""Keep what the directories and registries read correct."""

import json
import re
import struct
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from wikianywhere.engines import load
from wikianywhere.server import TOOL_NAMES

ROOT = Path(__file__).parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def _read(path: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((ROOT / path).read_text())
    return data


def test_the_registry_entry_names_the_image_of_this_version() -> None:
    entry = _read("server.json")

    assert entry["version"] == VERSION
    assert [package["identifier"] for package in entry["packages"]] == [
        f"ghcr.io/borjaouterelo/wikianywhere:{VERSION}"
    ]
    assert len(entry["description"]) <= 100


def test_the_image_proves_who_owns_the_registry_entry() -> None:
    label = re.search(
        r'^LABEL io\.modelcontextprotocol\.server\.name="([^"]+)"$',
        (ROOT / "Dockerfile").read_text(),
        re.MULTILINE,
    )

    assert label
    assert label[1] == _read("server.json")["name"]


def test_the_registry_entry_shows_an_icon_that_exists() -> None:
    (icon,) = _read("server.json")["icons"]
    path = icon["src"].removeprefix(
        "https://raw.githubusercontent.com/BorjaOuterelo/wikianywhere/main/"
    )
    width, height = struct.unpack(">II", (ROOT / path).read_bytes()[16:24])

    assert icon["sizes"] == [f"{width}x{height}"]


def test_a_release_updates_every_version() -> None:
    files = _read("release-please-config.json")["packages"]["."]["extra-files"]
    updated = {(file["path"], file["jsonpath"]) for file in files}

    assert {
        ("server.json", "$.version"),
        ("server.json", "$.packages[0].identifier"),
        ("plugin/.claude-plugin/plugin.json", "$.version"),
    } <= updated
    assert _read("plugin/.claude-plugin/plugin.json")["version"] == VERSION


def test_the_plugin_has_an_icon_the_directory_accepts() -> None:
    icon = (ROOT / "plugin/.claude-plugin/icon.png").read_bytes()
    width, height = struct.unpack(">II", icon[16:24])

    assert icon.startswith(b"\x89PNG")
    assert width == height
    assert 512 <= width <= 2048
    assert len(icon) < 2_000_000


def test_the_plugin_links_to_the_privacy_policy() -> None:
    url = _read("plugin/.claude-plugin/plugin.json")["privacyPolicyUrl"]

    assert url == "https://github.com/BorjaOuterelo/wikianywhere/blob/main/PRIVACY.md"
    policy = " ".join((ROOT / "PRIVACY.md").read_text().split())
    assert "The plugin stores nothing and sends nothing" in policy


def test_the_plugin_explains_itself_with_example_prompts() -> None:
    readme = (ROOT / "plugin/README.md").read_text()
    prose = re.sub(r"```.*?```", "", readme, flags=re.DOTALL)
    examples = readme.partition("## Try asking")[2].partition("\n## ")[0]

    assert len(prose.split()) >= 40
    assert len(re.findall(r"^- \"", examples, re.MULTILINE)) >= 3


def _texts() -> dict[str, str]:
    return {str(path.relative_to(ROOT)): path.read_text() for path in ROOT.glob("plugin/**/*.md")}


def test_the_plugin_leaves_the_server_address_to_each_user() -> None:
    """The directory takes only fixed addresses, and every wikianywhere has its own."""
    plugin = _read("plugin/.claude-plugin/plugin.json")

    assert not (ROOT / "plugin/.mcp.json").exists()
    assert not {"mcpServers", "userConfig"} & plugin.keys()


def test_the_plugin_installs_nothing_and_adds_no_server() -> None:
    """Nobody could review what it would bring. The user follows the project's guide instead."""
    commands = re.compile(
        r"\b(git (clone|pull)|curl|wget|mcp add|plugin install|npx|uvx|pip install"
        r"|docker (pull|run|compose (pull|run|up|build)))\b"
    )

    assert {
        name: found[0] for name, text in _texts().items() if (found := commands.search(text))
    } == {}


def test_the_plugin_names_every_tool_that_a_server_can_offer() -> None:
    readme = (ROOT / "plugin/README.md").read_text()
    offered = {*TOOL_NAMES}
    for name in ("plain", "claude-obsidian"):
        offered |= {tool.function.__name__ for tool in _tools_of(name)}

    assert set(re.findall(r"^\| `(\w+)` \|", readme, re.MULTILINE)) == offered


def _tools_of(name: str) -> Any:
    with tempfile.TemporaryDirectory() as folder:
        return load(name)(Path(folder) / "wiki", Path(folder) / "state").tools()


def test_the_skill_needs_nothing_from_the_internet() -> None:
    """The directory forbids fetching instructions from elsewhere."""
    [skill] = [text for name, text in _texts().items() if name.endswith("SKILL.md")]

    assert "http://" not in skill
    assert "https://" not in skill.replace("https://ADDRESS", "")


def test_a_release_is_explained_in_plain_words() -> None:
    """The release pull request fails here until someone writes its summary."""
    summary = ROOT / f"docs/releases/{VERSION}.md"

    assert summary.is_file(), f"write {summary.relative_to(ROOT)}: see docs/releasing.md"
    text = summary.read_text()
    assert "## What's new" in text
    assert "## How to update" in text
    assert not re.search(r"\]\((?!https://)", text), "GitHub shows it away from our other files"
