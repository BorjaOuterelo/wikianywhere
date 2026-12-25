"""Find the wiki engine that the owner chose.

Engines announce themselves with an entry point, ours too. Only the chosen one is imported:
an engine is code that can read everything the server can.
"""

import inspect
from collections.abc import Sequence
from importlib.metadata import EntryPoint, entry_points
from pathlib import Path

from wikianywhere.config import ConfigError
from wikianywhere.engines.base import API, Engine

GROUP = "wikianywhere.engines"
SETTING = "WIKIANYWHERE_ENGINE"
CLAUDE_OBSIDIAN = "claude-obsidian"
DEFAULT = CLAUDE_OBSIDIAN
_MARKER = ".claude-obsidian.json"


def installed() -> dict[str, str]:
    """Return the names of all engines, each with its package and version."""
    return {
        point.name: f"{point.dist.name} {point.dist.version}" if point.dist else "unknown"
        for point in _points()
    }


def choose(setting: str | None, wikis: Sequence[Path]) -> str:
    """Return the name of the engine for these folders, which may not exist yet."""
    if setting:
        return setting
    existing = [path for path in wikis if (path / "wiki").is_dir()]
    marked = [path for path in existing if (path / _MARKER).is_file()]
    if marked and len(marked) < len(existing):
        others = ", ".join(path.name for path in existing if path not in marked)
        raise ConfigError(
            f"some wikis belong to claude-obsidian and others don't ({others}), but a server has "
            f"one engine: set {SETTING}, or run a second server"
        )
    return CLAUDE_OBSIDIAN if marked else DEFAULT


def load(name: str) -> type[Engine]:
    """Import one engine, and refuse it if it can't work with this version."""
    point = next((point for point in _points() if point.name == name), None)
    if point is None:
        raise ConfigError(
            f"there is no engine {name!r}. {SETTING} can be: {', '.join(sorted(installed()))}"
        )
    try:
        engine = point.load()
    except Exception as error:
        raise ConfigError(f"the engine {name!r} can't be loaded: {error}") from error
    if not inspect.isclass(engine) or not issubclass(engine, Engine):
        raise ConfigError(f"the engine {name!r} must be a class that extends Engine")
    # An inherited number would say which version we have, not which one the author knew.
    written_for = vars(engine).get("api")
    if written_for is None:
        raise ConfigError(f"the engine {name!r} must say which interface it uses: api = {API}")
    if written_for != API:
        raise ConfigError(
            f"the engine {name!r} uses version {written_for} of the engine interface, and this "
            f"wikianywhere has version {API}: update the older of the two"
        )
    if missing := sorted(getattr(engine, "__abstractmethods__", ())):
        raise ConfigError(f"the engine {name!r} lacks: {', '.join(missing)}")
    return engine


def _points() -> Sequence[EntryPoint]:
    return list(entry_points(group=GROUP))
