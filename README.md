<h1 align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" width="100%" alt="wikianywhere: your LLM wiki, from every device, even while your computer is off. A phone and a browser reach the wiki on your server while the computer is off.">
</picture>
</h1>

<p align="center">
  <strong>A wiki that Claude keeps for you, from every Claude app, even while your computer is off.</strong>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#why-wikianywhere">Why?</a> ·
  <a href="docs/deployment.md">Deploy it</a> ·
  <a href="docs/threat-model.md">Security</a> ·
  <a href="CONTRIBUTING.md">Contribute</a>
</p>

<p align="center">
  <a href="https://github.com/BorjaOuterelo/wikianywhere/actions/workflows/ci.yml"><img src="https://github.com/BorjaOuterelo/wikianywhere/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-8839ef" alt="MIT license"></a>
  <a href="https://modelcontextprotocol.io"><img src="https://img.shields.io/badge/MCP-server-1e66f5" alt="MCP server"></a>
  <a href="https://modelcontextprotocol.io/extensions/skills/overview"><img src="https://img.shields.io/badge/MCP-Skills_extension-179299" alt="MCP Skills extension"></a>
  <a href="https://glama.ai/mcp/servers/BorjaOuterelo/wikianywhere"><img src="https://glama.ai/mcp/servers/BorjaOuterelo/wikianywhere/badges/score.svg" alt="wikianywhere on Glama"></a>
</p>

Give Claude an article on your phone, and find it linked into your notes on your laptop.
wikianywhere runs on a NAS, a home server or any Docker host, and serves one folder of plain
Markdown to claude.ai, the phone and desktop apps, and Claude Code. The method is Andrej
Karpathy's [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f):
Claude reads your sources and keeps a linked, sourced wiki for you.

> [!WARNING]
> wikianywhere is new. claude.ai, the phone app and Claude Code have all used it on a Synology
> NAS, behind the NAS's own reverse proxy. The two tunnels
> have not been tried yet. Keep a backup, and please
> [report what you find](https://github.com/BorjaOuterelo/wikianywhere/issues).

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/connect-dark.svg">
  <img src="docs/images/connect-light.svg" width="100%" alt="Your Claude apps connect over HTTPS, with your sign-in, through the secure connection that you choose: Tailscale, Cloudflare or your own proxy. They reach wikianywhere on your NAS or server. It runs the wiki engine that you choose, plain, claude-obsidian or your own, on your folder of Markdown files, which syncs with Obsidian on your computer.">
</picture>

**A source becomes knowledge you can use.** Share something once, and it's linked to what you
already know.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/ingest-dark.svg">
  <img src="docs/images/ingest-light.svg" width="100%" alt="Four steps. Share an article, a paper or your thoughts. The original is stored and never edited. Claude writes linked notes that cite their source. Later, any app finds the answer in your own notes.">
</picture>

**Nothing is written by surprise.** Every change is checked before it touches your notes.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/change-dark.svg">
  <img src="docs/images/change-light.svg" width="100%" alt="Three steps. Claude proposes a complete change. The server previews it and writes nothing. Then it applies exactly what was previewed, all or nothing, or refuses if a file changed meanwhile.">
</picture>

## Built on open standards

<p align="center">
  <a href="https://modelcontextprotocol.io"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/logos/mcp-dark.svg"><img src="docs/images/logos/mcp-light.svg" height="30" alt="Model Context Protocol"></picture></a>
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <a href="https://daringfireball.net/projects/markdown/"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/logos/markdown-dark.svg"><img src="docs/images/logos/markdown-light.svg" height="30" alt="Markdown"></picture></a>
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <a href="https://obsidian.md"><img src="docs/images/logos/obsidian.svg" width="34" height="34" alt="Obsidian"></a>
</p>

Your notes are Markdown files, and [Obsidian](https://obsidian.md) can open them.

wikianywhere is a server for the [Model Context Protocol®](https://modelcontextprotocol.io)
(MCP), the open standard that connects AI apps to tools and data. Two parts of it work together:

- **Tools** do the work: search, read, check, preview and apply. Their Python runs on your
  server, so a phone can use them too.
- **Skills** tell Claude how to do it well: add a source, answer from your notes, tidy up. The
  server delivers them itself, through MCP's official
  [Skills extension](https://modelcontextprotocol.io/extensions/skills/overview). You install
  nothing on each device, and the skills always match the server's version.

In Claude Code the skills appear as commands such as `/wiki:wiki-add`. The extension is new
and [apps are still adding it](https://modelcontextprotocol.io/extensions/client-matrix), so an
app without it gets the same instructions from a tool, `get_workflow`.

## What you get

- **The same skills everywhere.** Add, ask, save, tidy, research and rules,
  [delivered by the server](#built-on-open-standards) to each app you connect.
- **Few calls.** A search returns the passages themselves, so many questions take one
  call. Reading several notes also takes one.
- **Undo.** Every change can be taken back for 90 days, also a move or a deletion.
- **Rules that you own.** `wiki/rules.md` says what your wiki is for and how pages are written. You
  and Claude improve it together.
- **Changes that you can check.** Claude previews every change. The server applies
  exactly that preview, all or nothing, and refuses if a file has changed since.
- **Sources you can trace.** Originals are never edited, and pages say where a fact comes from
  and from when it is.
- **One wiki or several.** Keep subjects such as bikes and finances apart on one
  server. Claude can search all of them to find the right one. See
  [several wikis](docs/configuration.md#several-wikis).
- **Your own sign-in.** One owner, one password, and a read-only option for each app.
- **No lock-in.** A wiki is a folder of Markdown files. Remove wikianywhere and
  everything still opens in Obsidian.

## Engines

An engine decides how a wiki is searched, checked and changed. You choose one with a setting, and
[you can write your own](docs/engines.md) in about 100 lines of Python.

| | `plain`, the default | `claude-obsidian` |
| --- | --- | --- |
| What it is | Our own engine, made for this server | The unmodified [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian) |
| Ideas from | [Karpathy's LLM wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) and [Anthropic's work on agent memory](https://www.anthropic.com/research/components-of-agent-memory) | Karpathy's LLM wiki |
| Good at | Speed, undo, moving and merging pages, rules of your own | Evidence ledgers, filing modes, canvases and Bases |
| Save 5 pages | 0.13 s | 10.5 s |
| First search after a save | 0.02 s | 10 s |

Measured on a two-core NAS with hard disks and 30 pages. claude-obsidian is made for a computer,
where it is much faster. Compare them on your own machine with `scripts/compare_engines.py`.
An existing claude-obsidian wiki keeps its engine.

## Quick start

You need Docker Compose on a machine that stays on. This example uses Tailscale
Funnel, which needs a free account but no domain and no open router ports. The
[deployment guide](docs/deployment.md) covers a NAS, Cloudflare and sync.

```sh
git clone --recurse-submodules --shallow-submodules https://github.com/BorjaOuterelo/wikianywhere
cd wikianywhere
cp .env.example .env
mkdir vault

docker compose pull wikianywhere
docker compose run --rm wikianywhere hash-password   # put the result in .env
docker compose run --rm wikianywhere init
docker compose --profile tailscale up -d
```

Then add `https://YOUR-ADDRESS/mcp` in Claude under **Settings → Connectors → Add
custom connector**, and sign in with your password. Ask it to "add this to my
wiki" and paste something.

### Try it on your computer

This needs [uv](https://docs.astral.sh/uv/) and no account:

```sh
export WIKIANYWHERE_VAULT="$PWD/vault"
uv run wikianywhere init
claude mcp add wiki --env WIKIANYWHERE_VAULT="$WIKIANYWHERE_VAULT" -- "$PWD/.venv/bin/wikianywhere" stdio
```

### Claude plugin

The plugin is in [Claude's directory](https://claude.ai/directory): search for "wikianywhere". It adds
a skill that finds out why your server doesn't answer, and helps you plan one. It installs nothing.
In Claude Code you can also add it from this repository:

```
/plugin install wikianywhere --marketplace BorjaOuterelo/wikianywhere
```

## Questions

### How do I use my Obsidian notes from claude.ai or my phone?

claude.ai and the phone app can't open a folder on your computer. They need an MCP server with an
internet address. wikianywhere is one: run it where the notes are, add its address as a custom
connector, and sign in.

### Can I run Karpathy's LLM Wiki without leaving my computer on?

Yes. Run wikianywhere on a NAS, a home server or a rented one. There is a complete
[guide for a Synology NAS](docs/synology.md).

### Do I need Obsidian?

No. The wiki is a folder of Markdown files. Obsidian is a good way to read it and to see
how pages are linked, but the server never uses it.

### Can I use it with Obsidian's own skills?

Yes, they go well together. [Obsidian's official skills](https://github.com/obsidianmd/obsidian-skills)
teach Claude to write tables (`.base` files), maps (`.canvas` files) and callouts. wikianywhere saves them
on your server. For example, connect wikianywhere, add the skills in Claude Code:

```
/plugin marketplace add obsidianmd/obsidian-skills
/plugin install obsidian@obsidian-skills
```

and ask: "Add a page about my bike to my wiki, with a table of all my bikes and a map of how the
pages are linked."

We tried this with Claude Code and the engine `plain`. The skills that run commands, such as
`obsidian-cli`, work on a vault on your computer, not on the wiki on your server.

### Is it free?

wikianywhere is free and open source. You need a Claude plan that allows custom connectors, and a
machine that stays on. Claude reads and writes the wiki in your normal chats, so there is no API key
to pay for.

### Does it work with ChatGPT or other AI apps?

Nobody has tested that yet. MCP is an open standard, so other apps may connect, but everything here
was made and tested with Claude. [Tell us](https://github.com/BorjaOuterelo/wikianywhere/issues) if you
try it.

## Why wikianywhere?

Pick the tool that fits. These are good projects with different goals:

| | wikianywhere | [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian) on its own | [vault-cortex](https://github.com/aliasunder/vault-cortex) | [obsidian-web-mcp](https://github.com/jimprosser/obsidian-web-mcp) |
| --- | --- | --- | --- | --- |
| Made for | An LLM wiki, anywhere | An LLM wiki on your computer | Any Obsidian vault, anywhere | Any Obsidian vault, anywhere |
| claude.ai and phone | Yes | No | Yes | Yes |
| Ingests sources into linked, sourced notes | Yes | Yes | Not its goal | Not its goal |
| Search by meaning | No, by words | Optional | Yes | Optional |

Always at the same computer? claude-obsidian on its own is simpler. Want strong search over
notes you write yourself? Try vault-cortex. Compared in December 2026 from each project's own
documentation; [corrections are welcome](https://github.com/BorjaOuterelo/wikianywhere/issues).

## Tools

| Tool | What it does |
| --- | --- |
| `open_wiki` | The wiki's rules, its index and what happened last |
| `search_wiki` | The best passages from your pages, then from the sources |
| `read_pages` | Up to 20 files in one call |
| `list_pages` | The files in a folder |
| `check_wiki` | Problems that code can find, such as broken links |
| `get_workflow` | A skill's text, for chats that can't load skills |
| `preview_change` | Checks a complete change and writes nothing |
| `apply_change` | Writes what a preview showed |
| `undo_change` | Previews the opposite of an earlier change. Only `plain` has it |

With the engine `claude-obsidian` there are four more:

| Tool | What it does |
| --- | --- |
| `preview_capture` | Plans an exact copy of an inbox file, of any type, in the raw archive |
| `preview_mode` | Plans a switch between Generic, LYT, PARA and Zettelkasten filing |
| `suggest_path` | Where the filing mode would put a new page |
| `lint_wiki` | The full health report, with missing metadata and evidence problems |

With [several wikis](docs/configuration.md#several-wikis), each tool also takes the name of one.

With `plain`, a change can also move or delete pages. No tool deletes a source or runs a command.

## Limits

- The sources and notes that Claude reads go to Anthropic, as with anything you
  paste into a chat. Your vault as a whole stays on your machine.
- The server never visits websites. Claude reads a page with its own web tool, or you
  save it in the folder `raw/`.
- Search matches words, not meaning.
- Claude reads text files, up to 1 MiB each. To have a PDF or an image
  read, attach it to the chat.
- One owner for each server. It is not for teams.

## Documentation

- [Synology guide](docs/synology.md): an LLM Wiki on your NAS, step by step
- [Deployment](docs/deployment.md): NAS, tunnels, Obsidian sync, backups, upgrades
- [Configuration](docs/configuration.md): settings and commands
- [Threat model](docs/threat-model.md): what is protected, and what isn't
- [Privacy policy](PRIVACY.md): what your server keeps, and who else sees it
- [Engines](docs/engines.md): how they differ, and how to write one
- [Conformance](docs/conformance.md): how the claude-obsidian engine is held to the original
- [Design](docs/design.md) and [decision records](docs/adr/README.md)
- [Contributing](CONTRIBUTING.md)

## Credits and license

<p align="center">
  <a href="https://github.com/AgriciDaniel/claude-obsidian"><img src="https://raw.githubusercontent.com/AgriciDaniel/claude-obsidian/v3.1.1/assets/readme/hero.svg" width="60%" alt="claude-obsidian, by AgriciDaniel"></a>
</p>

The idea of a wiki that a model keeps is
[Andrej Karpathy's](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f). `plain`
also follows what [Anthropic](https://www.anthropic.com/research/components-of-agent-memory)
publishes about memory for agents, and its
[knowledge wiki example](https://github.com/anthropics/claude-quickstarts/tree/main/managed-agents/knowledge-wiki).
Neither is involved in this project.

The other engine is [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian) by
AgriciDaniel, included unmodified under the MIT license. `plain` uses none of its code. If that
engine is useful to you, give its project a star too. wikianywhere is also under the [MIT license](LICENSE). It
is an independent project, not affiliated with or endorsed by Andrej Karpathy, claude-obsidian,
Obsidian or Anthropic. Claude, Obsidian and Model Context Protocol are trademarks of
their owners. The “Synology” logo are trademarks of Synology, Inc., registered in the Republic of
China (Taiwan) and other regions. See [NOTICE](NOTICE) and [where the logos come from](docs/images/logos/README.md).
