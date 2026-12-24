"""Copy the deployment guide into the plugin, so that its skill needs nothing from the internet.

Run `python docs/bundle.py` after a change to the guide: a test fails if the copy is out of date.
"""

import posixpath
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
SOURCE = ROOT / "docs/deployment.md"
TARGET = ROOT / "plugin/skills/deploy/references/deployment.md"
REPOSITORY = "https://github.com/BorjaOuterelo/wikianywhere/blob/main/"


def bundled() -> str:
    """Return the guide with full addresses in place of links to other files."""

    def full(link: re.Match[str]) -> str:
        return f"]({REPOSITORY}{posixpath.normpath('docs/' + link[1])})"

    return re.sub(r"\]\((?!https?://|#)([^)]+)\)", full, SOURCE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    TARGET.parent.mkdir(exist_ok=True)
    TARGET.write_text(bundled(), encoding="utf-8")
