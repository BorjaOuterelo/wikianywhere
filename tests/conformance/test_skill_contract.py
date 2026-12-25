"""Run upstream's own skill rules against our adapted skills."""

import shutil
import unittest
from pathlib import Path

import pytest

from tests.conformance.conftest import UPSTREAM, load
from wikianywhere.engines.claude_obsidian import ClaudeObsidianEngine
from wikianywhere.skills import skill_names, skill_text

SKILLS = ClaudeObsidianEngine.skills
RULES = [
    "test_persistent_content_has_an_explicit_trust_boundary",
    "test_ambiguous_skill_routes_are_narrowed",
]


@pytest.mark.parametrize("rule", RULES)
def test_our_skills_follow_upstreams_rules(rule: str, tmp_path: Path) -> None:
    for folder in ("skills", "agents"):
        shutil.copytree(UPSTREAM / folder, tmp_path / folder)
    shutil.copy(UPSTREAM / "SECURITY.md", tmp_path)
    for name in skill_names(SKILLS):
        (tmp_path / "skills" / name / "SKILL.md").write_text(skill_text(SKILLS, name))
    rules = load(UPSTREAM / "tests/test_knowledge_contracts.py")
    vars(rules)["ROOT"] = tmp_path
    [case] = [value for value in vars(rules).values() if _has(value, rule)]

    result = unittest.TestResult()
    case(rule).run(result)

    assert result.testsRun == 1
    assert [trace for _, trace in result.failures + result.errors] == []


def _has(value: object, rule: str) -> bool:
    return isinstance(value, type) and issubclass(value, unittest.TestCase) and hasattr(value, rule)
