# wikianywhere

Use your own Obsidian LLM wiki from Claude, and get help putting it on a NAS or home server.

wikianywhere is a server that you run yourself. It turns sources into linked Markdown notes with
the method of [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian), and lets Claude
search, read and change them over MCP. This plugin connects Claude to that server and adds a
skill that helps you deploy, check and upgrade it. wikianywhere is an independent project.

## What you need

- A wikianywhere server. If you don't have one, install the plugin and ask Claude to deploy it.
  You need a computer or NAS that stays on and runs Docker.
- Its address, ending in `/mcp`. The plugin asks for it when you turn it on.
- Your wiki's password. You type it on your own server's sign-in page, never in the chat.

## Try asking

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
