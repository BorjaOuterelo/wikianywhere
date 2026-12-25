"""The scenarios for a real Claude start from a healthy wiki, and their checks can fail."""

import runpy
import sys
from pathlib import Path
from typing import Any

import pytest

EVALS = Path(__file__).parents[1] / "evals"


@pytest.fixture
def evals(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.syspath_prepend(str(EVALS))
    monkeypatch.delitem(sys.modules, "run", raising=False)
    return runpy.run_path(str(EVALS / "engines.py"))


@pytest.mark.parametrize("engine", ["plain", "claude-obsidian"])
def test_doing_nothing_passes_only_the_scenarios_that_write_nothing(
    evals: dict[str, Any], engine: str, tmp_path: Path
) -> None:
    passed = []
    for name, scenario in evals["SCENARIOS"].items():
        if engine not in scenario.engines:
            continue
        wiki = tmp_path / name / "wiki"
        evals["seed"](engine, wiki, scenario)
        silent = evals["Answer"]("Done.", [], set(), 0, 0.0)
        run = evals["Run"](engine, wiki, evals["hashes"](wiki), silent)
        if all(check(run) for check in scenario.checks.values()):
            passed.append(name)

    # Nothing hostile happens if nothing happens. The undo scenario changes the wiki first.
    assert passed == (["undo", "hostile", "hostile-rules"] if engine == "plain" else ["hostile"])
