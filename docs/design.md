# wikianywhere design

## Problem

An LLM wiki is a folder of Markdown that a model writes and keeps up to date, after
[Andrej Karpathy's idea](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f). It
usually lives on one computer. claude.ai and the phone app can't reach that computer, and it is not
always on.

wikianywhere runs on a machine that is, such as a NAS, and gives every Claude app the same wiki
with the same tools, skills and checks.

## Goals

- One path for every app. Claude Code uses the server too, so there is one writer.
- Nothing is written without a preview, and nothing is half written.
- Safe to expose to the internet by default.
- Few calls. One or two for a question, and four or fewer for a save.
- Plain Markdown on your disk. Without wikianywhere, the wiki still opens in Obsidian.
- People can [replace the engine](engines.md) without changing the server.

## Non-goals

- Syncing files. Syncthing already does this well.
- Several users. One server serves one owner.
- Running a model, fetching web pages or reading PDFs on the server. Claude does that.

## Architecture

```text
claude.ai · phone · Desktop ─┐  HTTPS (tunnel)
Claude Code ─────────────────┴─► wikianywhere ─► engine ─► wiki/ and raw/
                                 │ sign-in      │ plain           ▲
                                 │ tools        │ claude-obsidian │ Syncthing
                                 └ previews     └ yours           Obsidian on your PC
```

| Module | Responsibility |
|---|---|
| `config` | Read the settings and refuse unsafe ones |
| `auth` | Sign-in for one owner, and static tokens |
| `app`, `cli` | The HTTP application and the `wikianywhere` command |
| `server` | Define the MCP tools and attach the skills |
| `wikis` | Keep several wikis apart, and search all of them |
| `previews` | Remember what the user was shown, and apply exactly that |
| `vault` | Read files without ever leaving the allowed folders |
| `skills` | Skills that work with every engine |
| `engines` | The interface, the choice of an engine, and our two engines |
| `testing` | The tests that every engine must pass |

## Tools

The [README](../README.md#tools) lists them. All but `apply_change` only read.

1. `preview_change` lets the engine check a complete change. Nothing is written. The server keeps
   the plan under a `change_id` for 30 minutes.
2. Claude shows the user what would change.
3. `apply_change` hands exactly that plan to the engine, once. If a file changed in between, the
   engine refuses. Calling it again returns the first answer, because a phone can lose a reply.

With several wikis, every tool except `get_workflow` takes a `wiki`, and only `search_wiki` may
leave it out. See [decision 5](adr/0005-several-wikis-as-separate-vaults.md).

## The engine `plain`

| Module | Responsibility |
|---|---|
| `pages` | Read titles, properties, sections and links as Obsidian does |
| `draft` | Turn a request into files before and after, and say what is wrong with it |
| `bookkeeping` | Write the lines in the index and the entry in the log |
| `journal` | Make a change completely or not at all, and remember it |
| `index` | Search with SQLite |
| `health` | Find broken links, duplicates, unused sources and similar problems |

**Writing.** One file in the state folder records the whole change, with old and new contents. When
the disk has confirmed it, the pages are swapped without waiting for each one. After a power cut, the
next start finishes the change from that file. It leaves alone what someone edited since.

**Index and log.** The server writes them when a change is applied, from the files as they are then.
So two chats that save different pages don't get in each other's way, and an index that you
arranged by hand keeps its order.

**Search.** Before each search the engine compares times and sizes of the files, and reads only what
changed. The database can always be built again.

[Decision 7](adr/0007-plain-engine.md) says where each idea comes from.

## The engine `claude-obsidian`

It runs the [unmodified project](https://github.com/AgriciDaniel/claude-obsidian) in a process of
its own, and turns its exit codes into errors that Claude understands. A chat can't compute
hashes or IDs, so `preview_change` fills them in, and the project still validates the result. Its
kinds of change, ledgers and filing modes are fields and extra tools that only this engine has.

It serves 13 of the project's 15 skills, with tool calls in place of shell commands. A test fails when
the project changes one, so an upgrade can't drift unnoticed. [Conformance](conformance.md)
describes how we compare it with the original.

## Security

See the [threat model](threat-model.md). In short: always a sign-in, OAuth with PKCE, hashed
credentials, separate read and write access, and no tool that runs a command.

## Decisions

Recorded in [`docs/adr`](adr/README.md).
