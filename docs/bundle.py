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


# The directory flags commands that download code and run it, even in a guide, and asks for a
# link to the install steps instead.
DOWNLOADS = {
    """```sh
git clone --recurse-submodules --shallow-submodules https://github.com/BorjaOuterelo/wikianywhere
cd wikianywhere
cp .env.example .env
```
""": f"""Download wikianywhere as its
[install steps]({REPOSITORY}docs/deployment.md#1-prepare) show.
Then, in its folder, copy `.env.example` to `.env`.
""",
    """, then:

```sh
git pull --recurse-submodules
""": f""" and get the
new files as the [upgrade steps]({REPOSITORY}docs/deployment.md#upgrade) show. Then:

```sh
""",
}


def bundled() -> str:
    """Return the guide without download commands, and with full addresses in its links."""
    guide = SOURCE.read_text(encoding="utf-8")
    for command, link_to_steps in DOWNLOADS.items():
        if guide.count(command) != 1:
            raise ValueError(f"The guide no longer has this text, so update DOWNLOADS:\n{command}")
        guide = guide.replace(command, link_to_steps)

    def full(link: re.Match[str]) -> str:
        return f"]({REPOSITORY}{posixpath.normpath('docs/' + link[1])})"

    return re.sub(r"\]\((?!https?://|#)([^)]+)\)", full, guide)


if __name__ == "__main__":
    TARGET.parent.mkdir(exist_ok=True)
    TARGET.write_text(bundled(), encoding="utf-8")
