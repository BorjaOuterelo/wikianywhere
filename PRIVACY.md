# Privacy policy

Last updated: 25 December 2026.

wikianywhere is software that you run yourself. This policy covers the server and the Claude
Code plugin in this repository.

## What we collect

Nothing. The project has no servers of its own, no accounts, no analytics and no telemetry. Its
maintainers can't see your notes, your address, your password or that you use it.

## What your server keeps

All of it stays on the machine that you chose:

| Data | Where | How long |
| --- | --- | --- |
| Your notes and sources | The vault folder | Until you delete them |
| A search index of them | The state volume, or the vault with the engine `claude-obsidian` | Until you delete it |
| With the engine `plain`: the old and new text of each change, for undo. It includes deleted pages | The state volume | 90 days, and the last change of each page longer. To erase it, stop the server and delete the `history` folder |
| A hash of your password, never the password | Your settings | Until you change it |
| Each connected app's name and return address | The state volume | Until you delete the volume; apps that never signed in are removed as newer ones arrive |
| Hashes of sign-in keys | The state volume | Access ends after an hour, and renewal 60 days after its last use. `wikianywhere disconnect-all` deletes them all |
| Changes waiting for approval | Memory | 30 minutes at most |
| The time, method, path and result of each request | The container's log | As your container software is set |

The log never holds notes, passwords, keys or the addresses of visitors.

The plugin stores nothing and sends nothing itself. It only gives Claude instructions. When you
add your server to Claude, your Claude app or account keeps its address.

## Who else sees your data

The server contacts no other service. Two parties that you choose handle data from it:

- **Your AI app.** When Claude reads or changes notes, their text goes to Anthropic, under
  [Anthropic's privacy policy](https://www.anthropic.com/legal/privacy) and the terms of your
  account. Connect an app as read-only to stop it from changing notes.
- **Your public address.** Cloudflare can see the traffic of a Cloudflare Tunnel. Tailscale
  Funnel passes it on encrypted.

We never sell or share your data, because we never have it.

## Children

wikianywhere is not intended for people under 18.

## Your choices

To delete everything, remove the container, its volumes and the vault folder. To disconnect
Claude, remove the connector in Claude and run `wikianywhere disconnect-all`.

## Changes and contact

Changes to this policy appear in this file's history. For questions,
[open an issue](https://github.com/BorjaOuterelo/wikianywhere/issues) without private details.
To report a security problem, follow the [security policy](SECURITY.md).
