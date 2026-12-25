# wikianywhere design

Status: accepted for 0.1.0 · 2026-12-24

## Problem

[claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian) turns a folder
of Markdown into an LLM wiki, following
[Andrej Karpathy's pattern](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f).
It is a local plugin: its skills run Python commands on the machine that holds
the vault. claude.ai and the Claude phone app can't reach that machine, and a
computer at home is not always on.

wikianywhere runs the same core on an always-on host, such as a NAS, and exposes it
as one remote MCP server. Every Claude app uses the same tools, the same skills
and the same write checks.

## Goals

- One path for every client. Claude Code uses the server too, so there is one
  writer and one behavior.
- Keep claude-obsidian's guarantees: preview before apply, hash checks,
  create-only raw sources, recoverable writes.
- Safe to expose to the internet by default.
- Few calls per task. A question should take two or three tool calls.
- Plain Markdown on your disk. Removing wikianywhere leaves a normal vault.

## Non-goals

- Replacing claude-obsidian. We vendor it unmodified and send fixes upstream.
- Syncing files. Syncthing already does this well.
- Multiple users. One server serves one owner.
- Fetching web pages or parsing PDFs on the server. Claude does that and sends text.

## Architecture

```text
claude.ai · phone · Desktop ─┐  HTTPS (tunnel)
Claude Code ─────────────────┴─► wikianywhere ─► claude-obsidian core ─► vault/
                                 │ OAuth       (subprocess)           ▲
                                 │ tools                              │ Syncthing
                                 └ skills                  Obsidian on your PC
```

| Module | Responsibility |
|---|---|
| `config` | Read and validate settings; refuse unsafe combinations |
| `core` | Run the vendored CLI and turn its exit codes into typed errors |
| `vault` | Bounded, confined reads |
| `search` | Keep the core's BM25 index fresh and query it |
| `wikis` | Keep several wikis apart, and search all of them |
| `changes` | Turn a small change request into a transaction bundle; hold previews |
| `auth` | OAuth login for one owner, plus static tokens |
| `server` | Define the MCP tools and attach the skills |
| `app` | Assemble the HTTP application |
| `cli` | The `wikianywhere` command |

## Tools

| Tool | Writes | Purpose |
|---|---|---|
| `wiki_overview` | no | Hot cache, index, mode and health in one call |
| `search_wiki` | no | Ranked passages from the core's BM25 index |
| `read_notes` | no | Several files in one call, each with its SHA-256 |
| `list_notes` | no | Paths under `wiki/`, `inbox/` or `.raw/` |
| `lint_wiki` | no | The core's deterministic lint report |
| `get_workflow` | no | Skill text, for chats that can't load MCP skills |
| `preview_change` | no | Validate one complete change of any kind below and return a plan |
| `preview_capture` | no | Plan byte-exact copies of inbox files in `.raw/captured/` |
| `preview_mode` | no | Plan a change of the filing mode |
| `suggest_path` | no | The path that the core's router suggests for a new page |
| `apply_change` | yes | Apply exactly the plan that was previewed |

### What the server does for the model

A chat can't compute SHA-256 or generate canonical IDs, and resending whole
files wastes context. `preview_change` therefore accepts:

- `content` for new files, or `edits` (exact find and replace) for existing ones;
- `log_entry`, placed above the existing entries;
- source and claim records without IDs, hashes or timestamps, which the server
  fills in and merges into the ledgers.

The core still validates the finished bundle. wikianywhere adds convenience, never
an exception to the core's rules.

### Kinds of change

`operation` decides what a change may write. The core enforces it.

| Operation | May write | Also checked |
|---|---|---|
| `save` | `wiki/` | Catalog link, log entry and hot cache |
| `ingest` | `wiki/`, new `.raw/` files | The same, and the source ledger |
| `autoresearch` | `wiki/`, new `.raw/` files | |
| `markdown`, `lint-fix` | `wiki/` | |
| `canvas` | `wiki/canvases/` | JSON Canvas structure, IDs and file references |
| `base` | `.base` files in `wiki/` | YAML structure |
| `fold` | One page in `wiki/folds/`, the index and the log | All three together |

### Preview and apply

1. `preview_change` builds the bundle, runs the core's `workflow inspect` and
   stores it under the returned `approval_sha256`. Nothing is written.
2. Claude shows the summary to the user.
3. `apply_change(approval_sha256)` runs `workflow apply` with that hash.

If a file changed in between, the core exits 75 and nothing is written. Previews
are kept in memory, expire after 30 minutes and are limited in number.

### Several wikis

A server may hold several wikis. Each has its own core, reader, search index and pending
previews. With more than one, every tool except `get_workflow` takes a `wiki`, and only
`search_wiki` may leave it out. With one, the tools are the same as if this feature didn't
exist. See [decision 5](adr/0005-several-wikis-as-separate-vaults.md).

### Waiting for each other

The core locks the vault while it writes, and gives up after ten seconds. On a NAS with hard
disks one change can take longer, so the server makes changes and index updates wait in line
before they reach the core. If another program holds the lock, the tool asks Claude to make the
same call again: a preview stays valid.

## Skills

The server ships 13 of claude-obsidian's 15 skills over the
[Skills extension](https://modelcontextprotocol.io/extensions/skills/overview).
They are adapted from claude-obsidian: the judgment is the same, and the shell
commands become tool calls. `upstream.json` records the hash of each original,
and a test fails when upstream changes one, so an upgrade can't silently drift.
It also names the two skills that the server replaces: `wiki-retrieve` and `wiki-cli`.

A skill is only text. Its scripts become tools that run the core's Python in the
container. A skill that has no script, such as `think`, needs no tool.

claude-obsidian's agents don't travel over MCP. They are optional read-only
helpers, so the skills process sources one at a time instead.

## Security

See the [threat model](threat-model.md). In short: no unauthenticated mode on a
public address, OAuth with PKCE, hashed credentials at rest, separate read and
write scopes, and no tool that can delete a file or run a command.

## Decisions

Recorded in [`docs/adr`](adr/README.md).
