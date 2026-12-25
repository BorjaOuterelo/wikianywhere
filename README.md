<h1 align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" width="100%" alt="wikianywhere: your LLM wiki, from every device, even while your computer is off. A phone and a browser reach the wiki on your server while the computer is off.">
</picture>
</h1>

<p align="center">
  <strong>Your <a href="https://github.com/AgriciDaniel/claude-obsidian">claude-obsidian</a> wiki, from every Claude app, even while your computer is off.</strong>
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
</p>

Give Claude an article on your phone, and find it linked into your notes on your laptop.
wikianywhere runs on a NAS, a home server or any Docker host, and serves one folder of plain
Markdown to claude.ai, the phone and desktop apps, and Claude Code. The method is Andrej
Karpathy's [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f):
Claude reads your sources and keeps a linked, sourced wiki for you.

> [!WARNING]
> wikianywhere is new. It is tested against the real core, and claude.ai, the phone app and Claude
> Code have all used it on a Synology NAS, behind the NAS's own reverse proxy. The two tunnels
> have not been tried yet. Keep a backup, and please
> [report what you find](https://github.com/BorjaOuterelo/wikianywhere/issues).

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/connect-dark.svg">
  <img src="docs/images/connect-light.svg" width="100%" alt="Your Claude apps connect through a secure tunnel, with HTTPS and your sign-in, to wikianywhere on your NAS or server. It runs the unmodified claude-obsidian engine on your vault of Markdown files, which syncs with Obsidian on your computer.">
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

wikianywhere is a server for the [Model Context Protocol](https://modelcontextprotocol.io)
(MCP), the open standard that connects AI apps to tools and data. Two parts of it work together:

- **Tools** do the work: search, read, check, preview and apply. Their Python runs on your
  server, so a phone can use them too.
- **Skills** tell Claude how to do it well: ingest a source, answer from your notes, research a
  topic. The server delivers 13 of claude-obsidian's skills itself, through MCP's official
  [Skills extension](https://modelcontextprotocol.io/extensions/skills/overview). You install
  nothing on each device, and the skills always match the server's version.

In Claude Code the skills appear as commands such as `/wiki:wiki-ingest`. The extension is new
and [apps are still adding it](https://modelcontextprotocol.io/extensions/client-matrix), so an
app without it gets the same instructions from a tool, `get_workflow`.

## What you get

- **The same skills everywhere.** Ingest, query, save, lint, research, canvas, Bases and more,
  [delivered by the server](#built-on-open-standards) to each app you connect.
- **Few calls.** A search returns the passages themselves, so many questions take one
  call. Reading several notes also takes one.
- **The same behavior, tested.** 176 of claude-obsidian's own tests also run through
  wikianywhere's tools, and must end the same way. See [conformance](docs/conformance.md).
- **Changes that you can check.** Claude previews every change. The server applies
  exactly that preview, all or nothing, and refuses if a file has changed since.
- **Sources you can trace.** Raw sources are never edited, and a ledger links each
  claim to its evidence.
- **One wiki or several.** Keep subjects such as bikes and finances as separate vaults on one
  server. Claude can search all of them to find the right one. See
  [several wikis](docs/configuration.md#several-wikis).
- **Your own sign-in.** One owner, one password, and a read-only option for each app.
- **No lock-in.** The vault is a folder of Markdown files. Remove wikianywhere and
  everything still opens in Obsidian.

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
custom connector**, and sign in with your password. Ask it to "ingest this into my
wiki" and paste something.

### Try it on your computer

This needs [uv](https://docs.astral.sh/uv/) and no account:

```sh
export WIKIANYWHERE_VAULT="$PWD/vault"
uv run wikianywhere init
claude mcp add wiki --env WIKIANYWHERE_VAULT="$WIKIANYWHERE_VAULT" -- "$PWD/.venv/bin/wikianywhere" stdio
```

### Claude Code plugin

The plugin adds a skill that helps you deploy, connect and repair your server:

```
/plugin install wikianywhere --marketplace BorjaOuterelo/wikianywhere
```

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
| `search_wiki` | Ranked passages from your pages |
| `read_pages` | Up to 20 files in one call |
| `list_pages` | Files in the wiki, the inbox or the raw sources |
| `check_wiki` | Problems that code can find, such as broken links |
| `get_workflow` | A skill's text, for chats that can't load skills |
| `preview_change` | Checks a complete change and writes nothing |
| `apply_change` | Writes what a preview showed |
| `undo_change` | Previews the opposite of an earlier change, if the engine can |

claude-obsidian adds a few of its own:

| Tool | What it does |
| --- | --- |
| `preview_capture` | Plans an exact copy of an inbox file, of any type, in the raw archive |
| `preview_mode` | Plans a switch between Generic, LYT, PARA and Zettelkasten filing |
| `suggest_path` | Where the filing mode would put a new page |
| `lint_wiki` | The full health report, with missing metadata and evidence problems |

With [several wikis](docs/configuration.md#several-wikis), each tool also takes the name of one.

There is no tool that deletes a file or runs a command.

## Limits

- The sources and notes that Claude reads go to Anthropic, as with anything you
  paste into a chat. Your vault as a whole stays on your machine.
- Two of claude-obsidian's 15 skills are not served, because the server does their work
  itself: `wiki-retrieve` (the search index) and `wiki-cli` (reading through Obsidian).
- The server never visits websites. Claude reads a page with its own web tool, or you
  clip it into the inbox.
- Search matches words, not meaning.
- Claude reads text files, up to 1 MiB each. It can archive a PDF or image from the inbox,
  but not read it from there: attach it to the chat for that.
- One owner for each server. It is not for teams.

## Documentation

- [Deployment](docs/deployment.md): NAS, tunnels, Obsidian sync, backups, upgrades
- [Configuration](docs/configuration.md): settings and commands
- [Threat model](docs/threat-model.md): what is protected, and what isn't
- [Privacy policy](PRIVACY.md): what your server keeps, and who else sees it
- [Conformance](docs/conformance.md): how remote use is held to the original
- [Design](docs/design.md) and [decision records](docs/adr/README.md)
- [Contributing](CONTRIBUTING.md)

## Credits and license

The knowledge engine is [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian)
by AgriciDaniel, included unmodified under the MIT license. If wikianywhere is useful to
you, give that project a star too. wikianywhere is also under the [MIT license](LICENSE). It
is an independent project, not affiliated with or endorsed by claude-obsidian, Obsidian or
Anthropic. Claude and Obsidian are trademarks of their owners. See [NOTICE](NOTICE).
