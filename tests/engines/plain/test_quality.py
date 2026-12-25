"""Search quality on our own questions, stricter than for other engines."""

from pathlib import Path

from wikianywhere.engines.plain import PlainEngine
from wikianywhere.testing import LIBRARY, QUESTIONS


def test_the_right_page_is_first_for_every_question(tmp_path: Path) -> None:
    engine = PlainEngine(tmp_path / "wiki", tmp_path / "state")
    engine.create()
    for title, text in LIBRARY.items():
        (engine.wiki / f"wiki/{title}.md").write_text(text, "utf-8")

    first = {query: engine.search(query, 5).pages[0].path for query in QUESTIONS}

    assert first == {query: f"wiki/{title}.md" for query, title in QUESTIONS.items()}
