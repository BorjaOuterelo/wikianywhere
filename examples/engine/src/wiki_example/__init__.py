"""A whole wiki engine that counts words. It shows what an engine has to do, and little more."""

from pathlib import Path

from wikianywhere.engines.base import (
    Change,
    Engine,
    EngineError,
    FileSummary,
    Finding,
    Found,
    Overview,
    PageChangedError,
    Passage,
    Plan,
    Receipt,
    edited,
    new_change_id,
)
from wikianywhere.vault import Vault, VaultPathError

INDEX = "wiki/index.md"
RULES = "Write short pages. Add each new page to wiki/index.md in the same change."


class ExampleEngine(Engine):
    """Pages in one folder. Every method may be called from any thread."""

    api = 1
    folders = ("wiki",)
    writable = ("wiki",)

    def __init__(self, wiki: Path, state: Path) -> None:
        """Remember the folders. Don't read or write anything yet."""
        super().__init__(wiki, state)
        self._vault = Vault(wiki, folders=self.folders)

    def create(self) -> bool:
        """Make an empty wiki, unless there is one."""
        if (self.wiki / INDEX).exists():
            return False
        (self.wiki / "wiki").mkdir(parents=True, exist_ok=True)
        (self.wiki / INDEX).write_text("# Index\n", "utf-8")
        return True

    def open(self) -> Overview:
        """Say what a new chat needs to know."""
        return Overview(rules=RULES, index=self._read(INDEX) or "", recent="")

    def search(self, query: str, limit: int) -> Found:
        """Count the words of the query in each page."""
        words = query.lower().split()
        found = []
        for path in self._pages():
            text = self._read(path) or ""
            if score := sum(text.lower().count(word) for word in words):
                found.append(Passage(path, text[:1500], score))
        return Found(sorted(found, key=lambda passage: -passage.score)[:limit])

    def check(self) -> list[Finding]:
        """Find empty pages."""
        return [Finding("empty", path, "") for path in self._pages() if not self._read(path)]

    def plan(self, change: Change) -> Plan:
        """Work out the new text of each file, and write nothing."""
        before = {file.path: self._read(file.path) for file in change.files}
        after = {file.path: edited(file, before[file.path]) for file in change.files}
        files = [
            FileSummary(path, "create" if before[path] is None else "replace") for path in after
        ]
        problems = [f"{path} must end in .md" for path in after if not path.endswith(".md")]
        payload = (before, after)
        return Plan(new_change_id(change.title), files, problems, payload=payload)

    def apply(self, plan: Plan) -> Receipt:
        """Check that nothing changed meanwhile, then write.

        A power cut in the middle would leave half a change. `plain` shows how to avoid that.
        """
        before, after = plan.payload
        for path, text in before.items():
            if self._read(path) != text:
                raise PageChangedError(f"{path} changed since the preview")
        for path, text in after.items():
            file = self.wiki / path
            file.parent.mkdir(parents=True, exist_ok=True)
            draft = file.with_name(f".{file.name}.draft")
            draft.write_text(text, "utf-8")
            draft.replace(file)  # so that nobody ever reads half a page
        return Receipt(plan.change_id, list(after))

    def _pages(self) -> list[str]:
        files = self._vault.list_files("wiki", limit=100_000).entries
        return [file.path for file in files if file.path.endswith(".md")]

    def _read(self, path: str) -> str | None:
        """Read through `Vault`, which never leaves the wiki's own folders."""
        try:
            return self._vault.read(path).text
        except FileNotFoundError:
            return None
        except VaultPathError as error:
            raise EngineError(str(error)) from error
