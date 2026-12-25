"""Change one thing: put exact phrases first, and leave the rest to `plain`."""

from wikianywhere.engines.base import Found
from wikianywhere.engines.plain import PlainEngine


class ExactEngine(PlainEngine):
    """Our own engine with another order of results."""

    api = 1

    def search(self, query: str, limit: int) -> Found:
        """Move the passages that contain the whole query to the top."""
        found = super().search(query, limit)
        pages = sorted(found.pages, key=lambda page: query.lower() not in page.text.lower())
        return Found(pages, found.sources)
