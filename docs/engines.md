# Engines

An engine decides how a wiki is searched, checked and changed. wikianywhere does the rest: sign-in,
remote access, reading files, previews, several wikis, tools and skills. So an engine is small,
and you can write your own.

| Engine | Good for |
| --- | --- |
| `plain` | Most people. Simple pages, fast, and every change can be undone |
| `claude-obsidian` | People who use [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian) and want its evidence ledgers, filing modes and canvases |

`WIKIANYWHERE_ENGINE` [chooses one](configuration.md#engines). A server has one engine for all of its
wikis.

> **An engine is code.** It can read everything that the server can, including your notes and
> sign-ins. Install one only if you trust its author. wikianywhere loads only the engine that you name.

## Change one thing

Extend `plain` and replace a method. This engine only changes the order of the results:

```python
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
```

## Write a whole engine

Implement six methods. [The example](../examples/engine/src/wiki_example/__init__.py) does it in
about 100 lines.

| Method | What it must do |
| --- | --- |
| `create()` | Make a new wiki. Return `False` and change nothing if there is one |
| `open()` | Say what a new chat should know: rules, index and what happened last |
| `search(query, limit)` | Return the best passages, also from pages that were just edited elsewhere |
| `check()` | Find problems, and change nothing |
| `plan(change)` | Check a change and describe it. Write nothing |
| `apply(plan)` | Make exactly that change, or refuse if a file is no longer the same |

You can also add:

- `undo(change_id)`, which plans the opposite of an earlier change. The tool `undo_change` appears
  only if you write it;
- `tools()`, for extra tools. They read, or return a `Plan`;
- `warm()` and `close()`, to prepare something when the server starts and to finish it when it
  stops;
- `change`, a model that extends `Change` with fields of your own;
- `skills`, a folder of your own skills. Without it, Claude gets our general ones, which use only
  the general tools.

`wiki` is the folder of the wiki. `state` is a folder outside of it, for an index or a history. It
belongs to your engine alone. The methods and types are explained in
[`base.py`](../src/wikianywhere/engines/base.py).

Whatever an engine does, only `apply_change` writes, and only after a preview. The server refuses a
plan that names a file outside `writable`. It can't see what the code of an engine really does.

## Announce it

An engine is a normal Python package with an entry point:

```toml
[project.entry-points."wikianywhere.engines"]
meaning = "wiki_meaning:MeaningEngine"
```

`api = 1` says which version of the interface you wrote it for. If ours is another, the server
refuses to start and says so.

## Check it

One command tests any engine that is installed:

```sh
python -m wikianywhere.testing meaning
```

It checks that a plan writes nothing, that an edit from Obsidian is never overwritten, that
sources can't change, that eight chats can save at once, and that ten questions find their page.
It needs `pytest`. To run the same tests next to your own, extend `EngineTests` as
[the example does](../examples/engine/tests/test_engine.py).

To compare its speed with ours, get this repository and run
`uv run scripts/compare_engines.py --engine plain --engine meaning`.

## Use it with Docker

The container installs nothing while it runs, so make an image of your own:

```dockerfile
FROM ghcr.io/borjaouterelo/wikianywhere:latest
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /tmp/uv
USER root
RUN /tmp/uv pip install --python /build/.venv --no-cache wiki-meaning==1.0.0 && rm /tmp/uv
USER 1000:1000
```

Name that image in `compose.yaml`, and set `WIKIANYWHERE_ENGINE=meaning` in `.env`.

## Move a wiki from claude-obsidian to plain

Both keep Markdown pages in `wiki/`. Stop the server, make a backup, and then:

1. Rename the folder `.raw` to `raw`, and replace `.raw/` with `raw/` in the pages.
2. Move files that wait in `inbox/` to `raw/`.
3. Set `WIKIANYWHERE_ENGINE=plain`, start the server, and ask Claude to check the wiki.

`wiki/hot.md`, the ledgers in `wiki/meta/` and `.vault-meta/` are not used any more. You can keep or
delete them. `plain` adds new log entries at the end, below the old ones.

## Engines from the community

None yet. To add yours, open a pull request with its name, one sentence and a link. Its tests must pass
in public. We don't review its code.
