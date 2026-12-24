# 3. Make the server the only wiki writer

Status: accepted · 2026-12-24

## Context

claude-obsidian protects writes with a lock on the local filesystem. Its
documentation says the lock doesn't work across machines and asks for one writer
at a time. Syncthing would copy half-finished state between two writers.

## Decision

All Claude apps write through the server. Claude Code connects to it instead of
running the local plugin on a synced copy. `.vault-meta/` is excluded from sync.

## Consequences

- Hash checks catch edits that arrive from Obsidian through Syncthing: the
  preview fails and Claude reads the file again.
- When the server is offline you can still read and edit notes locally, but
  Claude can't update the wiki.
