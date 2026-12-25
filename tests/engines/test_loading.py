"""One setting names the engine, and nothing else is ever loaded."""

import sys
from pathlib import Path

import pytest

from wikianywhere.app import open_wikis
from wikianywhere.config import ConfigError, Settings
from wikianywhere.engines import DEFAULT, choose, installed, load
from wikianywhere.engines.claude_obsidian import ClaudeObsidianEngine
from wikianywhere.engines.plain import PlainEngine

GOOD = """
from wikianywhere.engines.plain import PlainEngine

class Mine(PlainEngine):
    api = 1
"""


@pytest.fixture
def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> object:
    """Return a function that installs a package with one engine."""
    monkeypatch.syspath_prepend(str(tmp_path / "packages"))

    def make(name: str, code: str) -> None:
        packages = tmp_path / "packages"
        info = packages / f"wiki_{name}-2.5.dist-info"
        info.mkdir(parents=True)
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: wiki-{name}\nVersion: 2.5\n")
        (info / "entry_points.txt").write_text(
            f"[wikianywhere.engines]\n{name} = wiki_{name}:Mine\n"
        )
        (packages / f"wiki_{name}.py").write_text(code)
        monkeypatch.delitem(sys.modules, f"wiki_{name}", raising=False)

    return make


def test_the_two_engines_come_from_entry_points() -> None:
    assert {"plain", "claude-obsidian"} <= set(installed())
    assert load("plain") is PlainEngine
    assert load("claude-obsidian") is ClaudeObsidianEngine


def test_an_installed_engine_is_loaded_by_name(install) -> None:  # type: ignore[no-untyped-def]
    install("mine", GOOD)

    assert issubclass(load("mine"), PlainEngine)
    assert installed()["mine"] == "wiki-mine 2.5"


def test_an_unknown_name_lists_the_known() -> None:
    with pytest.raises(ConfigError, match=r"'fancy'.*claude-obsidian, plain"):
        load("fancy")


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        (GOOD.replace("api = 1", "api = 7"), r"version 7 .* has version 1"),
        (GOOD.replace("api = 1", "pass"), "api = 1"),
        ("raise RuntimeError('no luck')", "no luck"),
        ("", "Mine"),
        ("Mine = 3", "Engine"),
        (
            "from wikianywhere.engines.base import Engine\nclass Mine(Engine):\n    api = 1",
            "apply, check, create, open, plan, search",
        ),
    ],
)
def test_an_engine_that_cant_work_is_explained(install, code: str, reason: str) -> None:  # type: ignore[no-untyped-def]
    install("mine", code)

    with pytest.raises(ConfigError, match=reason):
        load("mine")


def test_an_engine_that_isnt_named_is_never_imported(install) -> None:  # type: ignore[no-untyped-def]
    install("bad", "raise SystemExit('imported')")

    load("plain")
    assert "bad" in installed()
    assert "wiki_bad" not in sys.modules


def folder(tmp_path: Path, name: str, *, marker: bool) -> Path:
    (tmp_path / name / "wiki").mkdir(parents=True)
    (tmp_path / name / "wiki/index.md").write_text("# Index\n")
    if marker:
        (tmp_path / name / ".claude-obsidian.json").write_text("{}")
    return tmp_path / name


def test_existing_claude_obsidian_wikis_keep_their_engine(tmp_path: Path) -> None:
    old = folder(tmp_path, "old", marker=True)

    assert choose(None, [old]) == "claude-obsidian"
    assert choose(None, [old, tmp_path / "a new one"]) == "claude-obsidian"
    assert choose("plain", [old]) == "plain"


def test_a_new_wiki_gets_the_default(tmp_path: Path) -> None:
    assert choose(None, [tmp_path / "new"]) == DEFAULT == "claude-obsidian"


def test_a_mix_of_wikis_asks_for_the_setting(tmp_path: Path) -> None:
    wikis = [folder(tmp_path, "old", marker=True), folder(tmp_path, "other", marker=False)]

    with pytest.raises(ConfigError, match="WIKIANYWHERE_ENGINE"):
        choose(None, wikis)


def test_each_wiki_has_its_own_state_folder(tmp_path: Path) -> None:
    settings = Settings.from_environment(
        {
            "WIKIANYWHERE_VAULT": str(tmp_path / "vault"),
            "WIKIANYWHERE_WIKIS": "bikes,home",
            "WIKIANYWHERE_STATE_DIR": str(tmp_path / "state"),
            "WIKIANYWHERE_ENGINE": "plain",
        }
    )

    engines = [wiki.engine for wiki in open_wikis(settings)]

    assert all(type(engine) is PlainEngine for engine in engines)
    assert [engine.state for engine in engines] == [
        tmp_path / "state/wikis/bikes/plain",
        tmp_path / "state/wikis/home/plain",
    ]
