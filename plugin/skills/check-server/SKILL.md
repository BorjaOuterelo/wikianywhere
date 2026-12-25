---
name: check-server
description: "Find out why the user's own wikianywhere server doesn't answer, refuses a sign-in or can't save, and help them plan one. Use for: wikianywhere is not working, Claude can't reach my wiki, my wiki is read-only, which public address should my wikianywhere use."
---

# Check a wikianywhere server

wikianywhere is a wiki server that the user runs at home, on a NAS or another machine with Docker.
Help them find what is wrong with it, or decide how to run it.

## Rules

- This skill installs nothing, downloads nothing and adds no server to Claude. If something has to
  be installed or upgraded, send the user to the installation guide of the project, which its
  README links. They follow it themselves.
- Say what you want to look at before you do, and ask before you change a setting.
- Never ask for the password, an auth key or a tunnel token, and never print `.env`: it holds them.
- Never suggest publishing port 8765 or turning the sign-in off.

## Find the problem

Work from the outside in, and stop at the first thing that is wrong.

1. **Is it reachable?** The user turns off Wi-Fi on their phone and opens `https://ADDRESS/healthz`,
   with the address of their own server. It must show `{"status":"ok"}`. If it works only at
   home, the tunnel or the reverse proxy is the problem, because Claude connects from the internet.
2. **Is it protected?** `https://ADDRESS/mcp` must show "Authentication required". If it shows
   anything else, tell the user first.
3. **What does the server say?** On its machine, `docker compose logs wikianywhere` shows each
   request with its result, never notes or keys. A good connection looks like
   `POST /register 201`, `POST /token 200`, then `POST /mcp 200`.

| What you see | Likely cause |
| --- | --- |
| `POST / 404` in the log | The address in Claude is missing `/mcp` at the end |
| 421 on `/mcp` | `WIKIANYWHERE_PUBLIC_URL` is not the address that the user opens |
| 429 at sign-in | Five wrong passwords. Wait five minutes |
| Permission denied on `/vault` | `PUID` and `PGID` don't own the folder in `VAULT_PATH` |
| "not a wiki yet" | The wiki was never created. The installation guide shows how |
| Claude can read but not write | It was connected as read-only. Disconnect it and sign in again |
| "file changed" on every save | Something else, such as a sync tool, keeps editing that file |

## Plan a server

It needs a machine that stays on and runs Docker Compose, a folder for the notes, and a public HTTPS
address. Ask what the user has, and suggest one address:

- **Tailscale Funnel** if they have no domain. No port of the router has to be opened.
- **Cloudflare Tunnel** if they have a domain. Cloudflare can see the traffic.
- **The reverse proxy of their NAS** if it already serves other sites.

If the folder already holds notes, they need a backup first. A sync is not a backup.
