"""Keep what the directories and registries read correct."""

import json
import re
import runpy
import struct
import tomllib
from pathlib import Path
from typing import Any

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


def test_the_plugin_leaves_the_server_address_to_each_user() -> None:
    """The directory takes only fixed addresses, and every wikianywhere has its own."""
    plugin = _read("plugin/.claude-plugin/plugin.json")
    readme = (ROOT / "plugin/README.md").read_text()

    assert not (ROOT / "plugin/.mcp.json").exists()
    assert not {"mcpServers", "userConfig"} & plugin.keys()
    assert "claude mcp add --transport http wiki https://YOUR-ADDRESS/mcp" in readme
    assert "Add custom connector" in readme


def test_the_plugin_brings_its_own_guide() -> None:
    """The directory forbids fetching instructions from elsewhere."""
    skill = (ROOT / "plugin/skills/deploy/SKILL.md").read_text()
    guide = runpy.run_path(str(ROOT / "docs/bundle.py"))

    assert "references/deployment.md" in skill
    assert "https://github.com" not in skill
    assert guide["TARGET"].read_text() == guide["bundled"]()
    # The directory flags commands that download code and run it.
    assert not re.search(r"\b(git (clone|pull)|curl|wget)\b", guide["bundled"]())
    assert not re.search(r"\]\((?!https://|#)", guide["bundled"]())
