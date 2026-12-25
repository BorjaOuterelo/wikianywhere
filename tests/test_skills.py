import hashlib
import json
import re
from pathlib import Path

import pytest

from wikianywhere.engines.claude_obsidian import ClaudeObsidianEngine
from wikianywhere.server import TOOL_NAMES
from wikianywhere.skills import skill_names, skill_text

SKILLS = ClaudeObsidianEngine.skills
SKILL_NAMES = skill_names(SKILLS)
EXTRA_TOOLS = ("preview_capture", "preview_mode", "suggest_path", "lint_wiki")
UPSTREAM = Path(__file__).parents[1] / "vendor/claude-obsidian"


@pytest.mark.parametrize("name", SKILL_NAMES)
def test_adapted_skills_match_the_upstream_version_they_were_reviewed_against(
    name: str,
) -> None:
    """If this fails, upstream changed a skill. See docs/upgrading-the-core.md."""
    reviewed = json.loads((SKILLS / "upstream.json").read_text())

    assert digest(UPSTREAM / "skills" / name) == reviewed["skills"][name]


def test_every_upstream_skill_is_served_or_built_in() -> None:
    reviewed = json.loads((SKILLS / "upstream.json").read_text())
    upstream = {path.parent.name for path in UPSTREAM.glob("skills/*/SKILL.md")}

    assert upstream == {*SKILL_NAMES, *reviewed["built_in"]}
    assert set(reviewed["skills"]) == set(SKILL_NAMES)


def digest(folder: Path) -> str:
    """Hash a skill with its references and templates."""
    files = sorted(path for path in folder.rglob("*") if path.is_file())
    lines = [
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(folder).as_posix()}\n"
        for path in files
    ]
    return hashlib.sha256("".join(lines).encode()).hexdigest()


@pytest.mark.parametrize("name", SKILL_NAMES)
def test_skills_never_ask_for_a_shell(name: str) -> None:
    text = skill_text(SKILLS, name)

    assert "```bash" not in text
    assert "python3" not in text
    assert "$CORE" not in text


@pytest.mark.parametrize("name", SKILL_NAMES)
def test_skills_name_only_tools_that_exist(name: str) -> None:
    mentioned = set(re.findall(r"`([a-z]+_[a-z_]+)(?:\([^`]*\))?`", skill_text(SKILLS, name)))
    fields = {"change_id", "content_kind", "review_status", "independence_key"}
    fields |= {"next_offset", "child_keys", "entry_count", "methodology_role", "parent_id"}
    fields |= {"expected_sha256", "strict_properties"}

    assert mentioned - fields <= {*TOOL_NAMES, *EXTRA_TOOLS}


@pytest.mark.parametrize("name", [name for name in SKILL_NAMES if name != "think"])
def test_skills_that_touch_the_vault_say_which_tools_to_use(name: str) -> None:
    assert any(f"`{tool}`" in skill_text(SKILLS, name) for tool in (*TOOL_NAMES, *EXTRA_TOOLS))
