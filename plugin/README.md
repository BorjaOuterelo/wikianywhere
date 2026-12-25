# wikianywhere

Use your own Obsidian LLM wiki from Claude, and get help putting it on a NAS or home server.

wikianywhere is a server that you run yourself. It holds a wiki of linked Markdown pages, after
[Andrej Karpathy's idea](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f), and lets
Claude search, read and change them over MCP. This plugin adds a skill that helps you deploy, connect,
check and upgrade that server. wikianywhere is an independent project.

## What you need

- A wikianywhere server. If you don't have one, install the plugin and ask Claude to deploy it.
  You need a computer or NAS that stays on and runs Docker.
- Its address, ending in `/mcp`.
- Your wiki's password. You type it on your own server's sign-in page, never in the chat.

## Install

```
/plugin install wikianywhere --marketplace BorjaOuterelo/wikianywhere
```

## Connect your server

Everyone runs their own server, so you add its address yourself, once:

- **claude.ai and the phone app:** go to **Settings → Connectors → Add custom connector** and
  enter `https://YOUR-ADDRESS/mcp`.
- **Claude Code:** run this, then sign in with `/mcp`:

  ```sh
  claude mcp add --transport http wiki https://YOUR-ADDRESS/mcp
  ```

The server brings its own tools and wiki skills.

## Try asking

The first one needs only this plugin. The others need your server connected.

- "Help me deploy wikianywhere on my NAS."
- "Give me an overview of my wiki."
- "Ingest this article into my wiki, and show me the changes before you save them."
- "What does my wiki say about green tea? Link the notes that you used."
- "Check my wiki for broken links and notes without sources."

## Good to know

- Claude previews each change, and the server applies exactly that preview. No tool deletes a file.
- When you sign in, you can allow reading only.
- The notes that Claude reads go to Anthropic, like anything in a chat. The project itself
  collects nothing: see the [privacy policy](https://github.com/BorjaOuterelo/wikianywhere/blob/main/PRIVACY.md).

## If something goes wrong

Ask Claude "my wikianywhere server doesn't answer", or read the
[troubleshooting guide](https://github.com/BorjaOuterelo/wikianywhere/blob/main/docs/deployment.md#troubleshooting).
Report problems in [the issues](https://github.com/BorjaOuterelo/wikianywhere/issues), without
private details.
