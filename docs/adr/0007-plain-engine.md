# 7. Write our own engine and make it the default

Status: accepted · 2026-12-25

## Context

On a NAS, claude-obsidian took ten seconds to save five pages and as long for the next search. It
can't move, delete or undo. Its ledgers and filing modes are more than most personal wikis need.

## Decision

`plain` is our own engine, and new wikis use it. Existing claude-obsidian wikis keep theirs. It
follows two sources, and takes no code, text or file format from claude-obsidian. A test compares
the files and fails if ten words in a row are the same.

| Part | Comes from |
| --- | --- |
| Sources in `raw/` that never change, and a wiki that the model writes | Karpathy |
| `wiki/rules.md`, improved together with the user | Karpathy's "schema" |
| `index.md` with one line for each page, `log.md` that grows at the end | Karpathy |
| Add a source, ask, check, and save good answers | Karpathy |
| Search in pages and in sources | Anthropic, components of agent memory |
| Short rules that explain their purpose, exact figures, old values kept with dates | Anthropic, the same |
| Other names of a page, conflicts that stay visible | Anthropic, knowledge wiki example |
| Refuse to overwrite a newer page, keep earlier versions | Anthropic, memory stores |
| Few calls and whole passages as results | Anthropic, writing tools for agents |
| One durable record for each change, SQLite search, preview before each change | Our own choice of common techniques |

A change is written once as a record with the old and new contents. When the disk confirms it, the
change will happen, even after a power cut. The same record is the history that an undo reads.

## Consequences

- Saving five pages takes 0.13 s on the same NAS, and the next search 0.02 s.
- Making writes safe is now our job. Tests stop a change at every step and check the result.
- Search matches words, not meaning. An engine can replace that one method.
- The history holds old page contents, also of deleted pages, outside of the wiki. It keeps them
  for 90 days, and the last change of each page longer. It is not a backup.
