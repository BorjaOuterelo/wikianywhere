"""Compute canonical source IDs inside the core's own process.

The command line has no command for this, and a second implementation of its URL
rules would drift. Usage: `_bridge.py CORE_HOME < [[kind, locator, sha256], ...]`.
"""

import json
import sys

if __name__ == "__main__":
    sys.path.insert(0, sys.argv[1])
    from claude_obsidian.ledgers import stable_source_id  # type: ignore[import-not-found]

    json.dump([stable_source_id(*source) for source in json.load(sys.stdin)], sys.stdout)
