# 1. Run the claude-obsidian CLI as a subprocess

Status: accepted · 2026-12-24

## Context

claude-obsidian can be imported as Python or run through its command line. Its
Python functions are not documented as a public API. Its commands are: the
upstream skills call them.

## Decision

Vendor the project unmodified, pinned to a release, and run its CLI in a
subprocess for every core operation.

## Consequences

- Remote and local use go through the same entry point, so behavior matches.
- A crash or memory spike in the core doesn't take the server down.
- Each call pays for a Python start, a few hundred milliseconds at most.
- Exit codes and JSON output are our contract, and integration tests cover them
  against the real core.
- One exception: a small bridge script imports the core's function for stable source
  IDs, because no command exposes it. It also runs in a subprocess.
