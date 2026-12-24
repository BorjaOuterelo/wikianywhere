---
name: deploy
description: "Set up, check or upgrade a wikianywhere server on a NAS, a home server or any Docker host. Use for: deploy wikianywhere, install wikianywhere on my NAS, connect wikianywhere to claude.ai, wikianywhere is not working, upgrade wikianywhere."
---

# Deploy wikianywhere

Help the user run wikianywhere on a machine that stays on, then connect Claude to it.
The full guide is [references/deployment.md](references/deployment.md). Read it before the
first command.

## Rules

- Find out where it will run, how to reach that machine, whether Docker Compose is
  there, and which public address to use: Tailscale Funnel without a domain, or a
  Cloudflare Tunnel or the NAS's own reverse proxy with one. Ask only for what you can't check.
- Say what a command changes before you run it on another machine. Ask before
  anything that uses `sudo` or makes the server reachable from the internet.
- Never ask for the password, an auth key or a tunnel token in the chat. Give the
  user the command to run, and let them put secrets in `.env` themselves.
- If the vault already has notes, make sure that there is a backup before `init`.
- Never publish port 8765 directly, and never turn sign-in off.

## Steps

1. Get the release and copy `.env.example` to `.env`.
2. Set `VAULT_PATH`, `PUID`, `PGID` and `WIKIANYWHERE_PUBLIC_URL`. `PUID` and `PGID`
   must own the vault folder.
3. Run `docker compose pull wikianywhere` to download the ready-made image. The user
   then runs `docker compose run --rm wikianywhere hash-password` and puts the
   result in `.env`.
4. Run `docker compose run --rm wikianywhere init`, then `doctor` the same way.
5. Start it with the chosen profile, such as
   `docker compose --profile tailscale up -d`.
6. Check that `https://ADDRESS/healthz` answers from outside the home network and
   that `https://ADDRESS/mcp` answers 401 without a token.
7. The user adds `https://ADDRESS/mcp` as a custom connector in Claude's settings
   and signs in. For Claude Code, they run
   `claude mcp add --transport http wiki https://ADDRESS/mcp`, then sign in with `/mcp`.

## When something fails

Start with `docker compose logs wikianywhere` and `doctor`.

- 421 on `/mcp`: the address in the browser differs from `WIKIANYWHERE_PUBLIC_URL`.
- Permission denied: `PUID` and `PGID` don't own the vault.
- 429 at sign-in: wait five minutes after five wrong passwords.
