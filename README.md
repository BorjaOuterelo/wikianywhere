# wikiport

Use your Obsidian knowledge base from every Claude app, while your computer is off.

wikiport runs on a NAS, a home server or any Docker host. It serves a vault of
plain Markdown files to claude.ai, Claude on your phone, Claude Desktop and Claude
Code. The knowledge method is [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian),
an implementation of Andrej Karpathy's
[LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)
idea: Claude reads your sources and keeps a linked, sourced wiki for you.

```mermaid
flowchart LR
  apps["claude.ai, phone,<br>Desktop, Claude Code"] -- "HTTPS + sign-in" --> tunnel["Tailscale Funnel or<br>Cloudflare Tunnel"]
  subgraph nas["Your NAS or server"]
    tunnel --> server["wikiport"] --> core["claude-obsidian<br>core, unmodified"] --> vault[("Vault<br>Markdown files")]
  end
  vault <-- "Syncthing" --> obsidian["Obsidian on<br>your computer"]
```

> [!WARNING]
> wikiport is new. It is tested against the real core, and Claude Code has signed in and used it
> to save and find notes. The container image, the tunnels and claude.ai itself have
> not been tried on real hardware yet. Keep a backup, and please
> [report what you find](https://github.com/BorjaOuterelo/wikiport/issues).

## What you get

- **The same skills everywhere.** claude-obsidian's skills travel with the server through
  MCP's skills extension: ingest, query, save, lint, research, canvas, Bases and more. In
  Claude Code they appear as commands such as `/wiki:wiki-ingest`. Their Python runs on
  your server, so a phone can use them too.
- **Few calls.** A search returns the passages themselves, so many questions take one
  call. Reading several notes also takes one.
- **The same behavior, tested.** 176 of claude-obsidian's own tests also run through
  wikiport's tools, and must end the same way. See [conformance](docs/conformance.md).
- **Changes that you can check.** Claude previews every change. The server applies
  exactly that preview, all or nothing, and refuses if a file has changed since.
- **Sources you can trace.** Raw sources are never edited, and a ledger links each
  claim to its evidence.
- **Your own sign-in.** One owner, one password, and a read-only option for each app.
- **No lock-in.** The vault is a folder of Markdown files. Remove wikiport and
  everything still opens in Obsidian.

## Quick start

You need Docker Compose on a machine that stays on. This example uses Tailscale
Funnel, which needs a free account but no domain and no open router ports. The
[deployment guide](docs/deployment.md) covers a NAS, Cloudflare and sync.

```sh
git clone --recurse-submodules --shallow-submodules https://github.com/BorjaOuterelo/wikiport
cd wikiport
cp .env.example .env
mkdir vault

docker compose build
docker compose run --rm wikiport hash-password   # put the result in .env
docker compose run --rm wikiport init
docker compose --profile tailscale up -d
```

Then add `https://YOUR-ADDRESS/mcp` in Claude under **Settings → Connectors → Add
custom connector**, and sign in with your password. Ask it to "ingest this into my
wiki" and paste something.

### Try it on your computer

This needs [uv](https://docs.astral.sh/uv/) and no account:

```sh
export WIKIPORT_VAULT="$PWD/vault"
uv run wikiport init
claude mcp add wiki --env WIKIPORT_VAULT="$WIKIPORT_VAULT" -- "$PWD/.venv/bin/wikiport" stdio
```

### Claude Code plugin

The plugin connects Claude Code to your server and adds a skill that helps you deploy
and repair it:

```
/plugin install wikiport --marketplace BorjaOuterelo/wikiport
```

## Tools

| Tool | What it does |
| --- | --- |
| `wiki_overview` | Recent context, index and health in one call |
| `search_wiki` | Ranked passages from your notes |
| `read_notes` | Up to 20 files in one call |
| `list_notes` | Files in the wiki, the inbox or the raw sources |
| `lint_wiki` | Broken links, orphans, missing metadata and evidence problems |
| `get_workflow` | A skill's text, for chats that can't load skills |
| `preview_change` | Checks a complete change and writes nothing |
| `preview_capture` | Plans an exact copy of an inbox file, of any type, in the raw archive |
| `preview_mode` | Plans a switch between Generic, LYT, PARA and Zettelkasten filing |
| `suggest_path` | Where the filing mode would put a new page |
| `apply_change` | Writes what one of the previews showed |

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
- [Conformance](docs/conformance.md): how remote use is held to the original
- [Design](docs/design.md) and [decision records](docs/adr/README.md)
- [Contributing](CONTRIBUTING.md)

## Credits and license

The knowledge engine is [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian)
by AgriciDaniel, included unmodified under the MIT license. If wikiport is useful to
you, give that project a star too. wikiport is also under the [MIT license](LICENSE). It
is not affiliated with claude-obsidian, Obsidian or Anthropic. See [NOTICE](NOTICE).
