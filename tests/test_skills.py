import hashlib
import json
import re
from pathlib import Path

import pytest

from wikiport.server import TOOL_NAMES
from wikiport.skills import SKILL_NAMES, SkillName, skill_text, skills_directory

UPSTREAM = Path(__file__).parents[1] / "vendor/claude-obsidian"


@pytest.mark.parametrize("name", SKILL_NAMES)
def test_adapted_skills_match_the_upstream_version_they_were_reviewed_against(
    name: SkillName,
) -> None:
    """If this fails, upstream changed a skill. See docs/upgrading-the-core.md."""
    reviewed = json.loads((skills_directory() / "upstream.json").read_text())
    current = (UPSTREAM / "skills" / name / "SKILL.md").read_bytes()

    assert hashlib.sha256(current).hexdigest() == reviewed["skills"][name]


@pytest.mark.parametrize("name", SKILL_NAMES)
def test_skills_never_ask_for_a_shell(name: SkillName) -> None:
    text = skill_text(name)

    assert "```bash" not in text
    assert "python3" not in text
    assert "$CORE" not in text


@pytest.mark.parametrize("name", SKILL_NAMES)
def test_skills_name_only_tools_that_exist(name: SkillName) -> None:
    mentioned = set(re.findall(r"`([a-z]+_[a-z_]+)(?:\([^`]*\))?`", skill_text(name)))
    fields = {"approval_sha256", "expected_sha256", "content_kind", "review_status"}
    fields |= {"independence_key", "next_offset", "refresh_after_days"}

    assert mentioned - fields <= set(TOOL_NAMES)
    assert mentioned & set(TOOL_NAMES)
