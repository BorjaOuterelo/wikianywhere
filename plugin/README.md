# wikianywhere

Find out what is wrong with your own wikianywhere server, and plan a new one.

wikianywhere is a server that you run yourself, on a NAS or another computer at home. It holds a wiki
of linked Markdown pages, after
[Andrej Karpathy's idea](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f), and
Claude can search, read and change it. wikianywhere is an independent project.

## What this plugin does

It adds one skill, `check-server`. Claude uses it to find out why your server doesn't answer,
refuses a sign-in or can't save, and to help you choose how to run one.

The plugin contains only instructions. It has no program, installs nothing, downloads nothing and
adds no server to Claude.

## What you need

A wikianywhere server that you or your organization runs. If you have none, the
[project's page](https://github.com/BorjaOuterelo/wikianywhere) explains what it is and how to
install it yourself. You also connect it to Claude yourself, with the whole address of your server.
The project has no server of its own, so there is no address that works for everyone.

## Try asking

- "My wikianywhere server doesn't answer. Help me find out why."
- "Claude can read my wiki but can't save. What is wrong?"
- "I have a Synology NAS and no domain. Which address should my wikianywhere use?"

## The tools of your server

This is the complete list of the tools that a wikianywhere server offers to Claude. They come from
your server, not from this plugin.

| Tool | What it does |
| --- | --- |
| `open_wiki` | Shows the rules of the wiki, its index and the latest changes |
| `search_wiki` | Finds passages by their words |
| `read_pages` | Reads up to 20 pages or sources |
| `list_pages` | Lists the files in a folder of the wiki |
| `check_wiki` | Finds problems such as broken links |
| `get_workflow` | Returns one of the server's own instructions, such as how to add a source |
| `preview_change` | Checks a change and shows what it would do. Writes nothing |
| `apply_change` | Writes a change that was previewed, exactly as it was shown |
| `undo_change` | Previews the opposite of an earlier change. Only with the engine `plain` |
| `preview_capture` | Previews copying files into the archive. Only with `claude-obsidian` |
| `preview_mode` | Previews another way of filing pages. Only with `claude-obsidian` |
| `suggest_path` | Suggests where a page belongs. Only with `claude-obsidian` |
| `lint_wiki` | Checks the evidence behind the pages. Only with `claude-obsidian` |

An engine is the part of the server that keeps the wiki. `plain` and `claude-obsidian` come with it. If
you install another one on your server, it can add tools of its own.

**What they can do:** read and write files in the wiki folder that you chose and, with `plain`, move
and delete pages. Only `apply_change` writes, and only what a preview showed.

**What they can't do:** run commands or code, open other folders or accounts, or contact other
services. You can also connect Claude as read-only.

## Your data

The notes that Claude reads go to Anthropic, like anything in a chat. The project itself collects
nothing: see the [privacy policy](https://github.com/BorjaOuterelo/wikianywhere/blob/main/PRIVACY.md).

## Help

Report problems in [the issues](https://github.com/BorjaOuterelo/wikianywhere/issues), without
private details.
