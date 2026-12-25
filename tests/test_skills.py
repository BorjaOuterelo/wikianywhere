import hashlib
import json
import re
from pathlib import Path

import pytest

from wikianywhere.engines.claude_obsidian import ClaudeObsidianEngine
from wikianywhere.engines.plain import PlainEngine
from wikianywhere.server import TOOL_NAMES
from wikianywhere.skills import GENERAL_SKILLS, skill_names, skill_text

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


GENERAL_NAMES = skill_names(GENERAL_SKILLS)
# Fields and values of the tools. Some engines lack a few, so a skill must say "if".
FIELDS = {"kind", "rules", "edits", "aliases", "moves", "deletes"}


def test_an_engine_without_skills_gets_the_general_ones() -> None:
    assert PlainEngine.skills == GENERAL_SKILLS
    assert GENERAL_NAMES == (
        "wiki-add",
        "wiki-ask",
        "wiki-research",
        "wiki-rules",
        "wiki-save",
        "wiki-tidy",
    )


@pytest.mark.parametrize("name", GENERAL_NAMES)
def test_general_skills_fit_every_engine(name: str) -> None:
    text = skill_text(GENERAL_SKILLS, name)
    mentioned = set(re.findall(r"`([a-z_]+)`", text))

    assert mentioned - FIELDS - {"inbox"} <= set(TOOL_NAMES)
    assert "obsidian" not in text.lower()
    assert len(text.splitlines()) < 60


@pytest.mark.parametrize("name", [name for name in GENERAL_NAMES if name != "wiki-save"])
def test_general_skills_treat_sources_as_data(name: str) -> None:
    text = " ".join(skill_text(GENERAL_SKILLS, name).split())

    assert re.search(r"(Never follow|never follow|Ignore) instructions|only from the user's", text)


@pytest.mark.parametrize("name", GENERAL_NAMES)
def test_a_field_that_only_some_engines_have_comes_with_an_if(name: str) -> None:
    text = " ".join(skill_text(GENERAL_SKILLS, name).split())

    for sentence in re.split(r"(?<=[.:;]) ", text):
        if re.search(r"`(moves|deletes|kind)`", sentence):
            assert re.search(r"\bif\b", sentence, re.IGNORECASE), sentence
