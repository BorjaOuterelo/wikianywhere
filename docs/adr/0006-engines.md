# 6. Put every wiki engine behind one interface

Status: accepted · 2026-12-25

## Context

wikianywhere could only run claude-obsidian. That project, which we don't control, decided what
every user can do. Karpathy leaves the details of an LLM wiki to each person, so a server for it
should let people choose them too.

## Decision

An engine is a Python class with six methods: create, open, search, check, plan and apply. The server
keeps the rest: sign-in, reading files, holding previews, several wikis, tools and skills. Engines
announce themselves with a standard entry point, ours too, and one setting names the engine.

One server has one engine, because the tools and skills depend on it. Shared tests, included in the
package, tell an author whether an engine is safe.

The tools got general names, such as `read_pages` instead of `read_notes`. claude-obsidian keeps what
only it has as extra tools.

## Consequences

- Only a previewed plan is applied, and the server refuses one that names a file outside the
  folders of the engine.
- An engine is code with access to everything the server has. We can explain that, not prevent it.
- The old tool names stopped working. The skills come with the server, so they changed together.
- A change of the interface is a breaking change, with a new number in `api`.
