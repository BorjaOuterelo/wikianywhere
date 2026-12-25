"""Find the problems that need no model to find."""

from collections.abc import Collection, Iterator, Mapping

from wikianywhere.engines.base import Finding
from wikianywhere.engines.plain.draft import INDEX, LOG, LONG_PAGE_LINES, RAW, RULES
from wikianywhere.engines.plain.pages import Page, Paths, name_of, same

# A small wiki may well say more than its first source.
SMALL_WIKI_BYTES = 40_000


def find_problems(
    pages: Mapping[str, Page], files: Mapping[str, int], others: Collection[str] = ()
) -> list[Finding]:
    """Check all `pages`, among `files` with their sizes. Links may also lead to `others`."""
    paths = Paths([*files, *others])
    links = {
        path: {link: paths.find(link, path) for link in page.links}
        for path, page in pages.items()
        if path != LOG  # It may name pages that are gone.
    }
    own = {path: page for path, page in pages.items() if path not in {INDEX, LOG, RULES}}
    linked = {
        target
        for path, found in links.items()
        if path != INDEX
        for target in found.values()
        if target != path
    }
    listed = set(links.get(INDEX, {}).values())
    findings = [
        Finding("broken-link", path, ", ".join(f"[[{link}]]" for link in missing))
        for path, found in links.items()
        if (missing := [link for link, target in found.items() if target is None])
    ]
    findings += [Finding("orphan", path, "no page links to it") for path in own.keys() - linked]
    findings += [Finding("not-in-index", path, "") for path in own.keys() - listed]
    findings += [Finding("no-summary", path, "") for path, page in own.items() if not page.summary]
    findings += [
        Finding("long-page", path, f"{page.lines} lines")
        for path, page in own.items()
        if page.lines > LONG_PAGE_LINES
    ]
    findings += _same_names(own)
    sources = {path: size for path, size in files.items() if path.startswith(RAW)}
    findings += [
        Finding("unused-source", path, "no page links to it") for path in sources.keys() - linked
    ]
    size = sum(page.size for page in own.values())
    if sources and size > max(SMALL_WIKI_BYTES, sum(sources.values())):
        detail = f"the pages have {size} bytes, and their sources {sum(sources.values())}"
        findings.append(Finding("outgrows-sources", "wiki", detail))
    return sorted(findings, key=lambda finding: (finding.kind, finding.path))


def _same_names(pages: Mapping[str, Page]) -> Iterator[Finding]:
    owners: dict[str, str] = {}
    for path, page in pages.items():
        for name in {same(name): name for name in (name_of(path), *page.aliases)}.values():
            owner = owners.setdefault(same(name), path)
            if owner != path:
                yield Finding("same-name", path, f"{owner} is also called {name!r}")
