"""Keep the documentation true."""

import re
from pathlib import Path

import pytest

from wikianywhere.cli import main
from wikianywhere.config import _KNOWN, PREFIX
from wikianywhere.server import TOOL_NAMES

ROOT = Path(__file__).parents[1]
PAGES = [
    *ROOT.glob("*.md"),
    *ROOT.glob("docs/**/*.md"),
    *ROOT.glob("plugin/**/*.md"),
    *ROOT.glob(".github/**/*.md"),
]


@pytest.mark.parametrize("page", PAGES, ids=lambda page: str(page.relative_to(ROOT)))
def test_local_links_lead_somewhere(page: Path) -> None:
    targets = re.findall(r"\]\((?!https?://|#|mailto:)([^)#]+)", page.read_text())

    assert [target for target in targets if not (page.parent / target).exists()] == []


def test_every_setting_is_documented() -> None:
    documented = set(
        re.findall(r"`(WIKIANYWHERE_\w+)`", (ROOT / "docs/configuration.md").read_text())
    )

    assert documented == {PREFIX + name for name in _KNOWN}


def test_every_tool_is_documented() -> None:
    readme = (ROOT / "README.md").read_text()

    assert [name for name in TOOL_NAMES if f"`{name}`" not in readme] == []


def test_every_command_is_documented(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])
    commands = re.findall(r"^    ([a-z-]+)  ", capsys.readouterr().out, re.MULTILINE)
    page = (ROOT / "docs/configuration.md").read_text()

    assert commands
    assert [name for name in commands if f"`{name}`" not in page] == []


def test_the_example_settings_match_compose() -> None:
    used = set(re.findall(r"\$\{(\w+)", (ROOT / "compose.yaml").read_text()))
    offered = set(re.findall(r"^(\w+)=", (ROOT / ".env.example").read_text(), re.MULTILINE))

    assert used - {"WIKIANYWHERE_VERSION"} == offered
