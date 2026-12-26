# Karpathy's LLM Wiki on a Synology NAS

This guide puts an [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) on a
Synology NAS, so that Claude can read and write it from claude.ai, the phone app and Claude Code. Your
computer can be off. The notes are Markdown files in a normal folder, and Obsidian can open them.

It was tested on a DS218+ with DSM 7, 2 GB of memory and hard disks, with the NAS's own reverse proxy.

## What is an LLM Wiki?

An LLM Wiki is a folder of linked Markdown pages that an AI writes and keeps up to date, from sources
that you choose. You ask questions and add sources. The AI does the filing: it updates the pages,
the links and the index. The idea is Andrej Karpathy's.

Claude Code can do this with a folder on your computer. But claude.ai and the phone app can't open that
folder. They can use an MCP server, which is a small program that offers tools to Claude over the
internet. wikianywhere is that program, and it runs on the NAS next to your notes.

## What you need

- A Synology that can run **Container Manager**. Synology lists the models on its package page.
- **SSH**, for a few commands. Turn it on in Control Panel → Terminal & SNMP.
- **A name for your NAS on the internet**, such as `wiki.example.com`, with ports 80 and 443 of
  your router sent to the NAS. If you can't or don't want to do that, use one of the
  [two tunnels](deployment.md#3-choose-a-public-address) instead of step 4.
- **A Claude plan that allows custom connectors.**

## 1. Copy the files to the NAS

You don't need `git`. On the
[releases page](https://github.com/BorjaOuterelo/wikianywhere/releases/latest), download **Source code
(zip)**, unpack it, and copy the folder with File Station to `docker/wikianywhere/app`.

Then connect with SSH, as the user who will own the notes:

```sh
mkdir /volume1/docker/wikianywhere/vault
cd /volume1/docker/wikianywhere/app
cp .env.example .env
id
```

`id` prints your user number (`uid`) and group number (`gid`).

## 2. Fill in the settings

Edit `.env`. With `vi`, press `i` to write, and Esc, `:wq` and Enter to save.

```sh
VAULT_PATH=/volume1/docker/wikianywhere/vault
PUID=1026
PGID=100
WIKIANYWHERE_PUBLIC_URL=https://wiki.example.com
```

`PUID` is your `uid` and `PGID` is your `gid`.

Now choose a long password that you use nowhere else. This command asks for it and prints a hash:

```sh
sudo docker compose pull wikianywhere
sudo docker compose run --rm wikianywhere hash-password
```

Put the hash in `.env`, after `WIKIANYWHERE_PASSWORD_HASH=`.

## 3. Create the wiki and start it

```sh
sudo docker compose run --rm wikianywhere init
sudo docker compose up -d wikianywhere
sudo docker compose exec wikianywhere wikianywhere doctor
```

`doctor` prints one line for each check. They should all say `ok`.

## 4. Give it an address

Claude's servers call your NAS, so the address must work from the internet, with HTTPS.

1. **Reverse proxy.** In Control Panel → Login Portal → Advanced → Reverse Proxy, create a rule from
   HTTPS, `wiki.example.com`, port 443, to HTTP, `localhost`, port 8765.
2. **Certificate.** In Control Panel → Security → Certificate, add a Let's Encrypt certificate for the
   name. Then open Settings on the same page and choose it for the new rule.

Turn off Wi-Fi on your phone and open `https://wiki.example.com/healthz`. It must show
`{"status":"ok"}`.

## 5. Connect Claude

On claude.ai, open Settings → Connectors → Add custom connector, and enter
`https://wiki.example.com/mcp`. Don't forget `/mcp` at the end. Sign in with the password from step 2.
The phone and desktop apps get the connector from your account.

Start a new chat and try:

- "Open my wiki. What can you do with it?"
- "Add this article to my wiki," with the text or a link.
- "What does my wiki say about …?"

The server previews every change, and Claude can only write exactly what a preview showed.

## 6. Open it in Obsidian (optional)

Open the folder `vault` as a vault, over a network share or a copy that
[Syncthing](deployment.md#5-open-the-vault-in-obsidian) keeps on your computer. Obsidian only shows the
files, so the wiki works without it.

## How fast is it on a NAS?

These are measurements from the DS218+, with about 30 pages:

| | Engine `plain`, the default | Engine `claude-obsidian` |
| --- | --- | --- |
| Save 5 pages | 0.13 s | 10.5 s |
| First search after a save | 0.02 s | 10 s |

claude-obsidian is made for a computer, where it is much faster. In a chat you will mostly wait
for Claude to think, not for the NAS. With `plain`, the server used about 65 MB of memory.

## Is it safe to open this to the internet?

It is a risk that you take, so keep it small:

- Nobody can read or write without your sign-in. After five wrong passwords, it makes everyone wait.
- Claude can only reach the wiki's folders, and it can't run commands on your NAS.
- What Claude reads goes to Anthropic, like anything you paste into a chat. Don't put passwords
  or other secrets in the wiki.
- wikianywhere is a young project. Read the [threat model](threat-model.md), and keep the NAS updated.

## Back up

Put the folder `vault` in Hyper Backup, or use snapshots if your model has them. Claude can undo its own
changes for 90 days, but that doesn't help if the disk breaks.

## When something doesn't work

Look at the log, and then at the [list of symptoms](deployment.md#troubleshooting):

```sh
sudo docker compose logs wikianywhere
```

| What you see | What to do |
| --- | --- |
| `docker: command not found` | Use `/usr/local/bin/docker` |
| Permission denied on `/vault` | `PUID` and `PGID` don't match the owner of the folder |
| Claude says it found no MCP server | Add `/mcp` at the end of the address |
| It works at home but not in Claude | The router doesn't send port 443 to the NAS |
