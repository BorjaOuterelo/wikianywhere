"""Keep the documentation true."""

import re
import runpy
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
    *ROOT.glob("examples/**/*.md"),
    *ROOT.glob(".github/**/*.md"),
]


@pytest.mark.parametrize("page", PAGES, ids=lambda page: str(page.relative_to(ROOT)))
def test_local_links_lead_somewhere(page: Path) -> None:
    text = page.read_text()
    targets = re.findall(r"\]\((?!https?://|#|mailto:)([^)#]+)", text)
    targets += re.findall(r'(?:src|srcset|href)="(?!https?://|#)([^"#]+)', text)

    assert [target for target in targets if not (page.parent / target).exists()] == []


def test_the_code_in_the_guide_is_the_code_of_the_example() -> None:
    [code] = re.findall(r"```python\n(.*?)```", (ROOT / "docs/engines.md").read_text(), re.DOTALL)

    assert code == (ROOT / "examples/engine/src/wiki_example/exact.py").read_text()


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


def test_the_pictures_match_their_source() -> None:
    images = ROOT / "docs/images"
    source = runpy.run_path(str(images / "build.py"))

    drawn = {
        f"{name}-{theme}.svg": source["draw"](name, theme)
        for name in source["PICTURES"]
        for theme in source["THEMES"]
    } | {"icon.svg": source["icon"]()}

    assert {file.name: file.read_text() for file in images.glob("*.svg")} == drawn


def test_every_picture_has_a_description_and_both_themes() -> None:
    readme = (ROOT / "README.md").read_text()
    pictures = re.findall(r"<picture>.*?</picture>", readme, re.DOTALL)

    drawn = {path.name for path in (ROOT / "docs/images").glob("*-dark.svg")}
    shown = {Path(name).name for name in re.findall(r'srcset="([^"]+)"', readme)}
    assert drawn <= shown
    for picture in pictures:
        assert re.search(
            r'dark\)" srcset="docs/images/([\w/]+)-dark\.svg".*src="docs/images/\1-light',
            picture,
            re.DOTALL,
        )
        shortest = 1 if "/logos/" in picture else 40  # a logo is described by its name
        assert re.search(rf'alt="[^"]{{{shortest},}}"', picture)
