# Deployment

Run wikianywhere on a machine that stays on, give it a public HTTPS address, and connect
Claude to it. claude.ai connects from Anthropic's servers, so an address that only
works at home is not enough for the web and phone apps.

## 1. Prepare

You need Docker with Compose v2. On a Synology NAS that is Container Manager, on a
QNAP it is Container Station. Models that can't run containers can still hold the vault
while wikianywhere runs on another machine, but give wikianywhere a local copy through
Syncthing. File locks over a network share are not reliable.

Download wikianywhere as its
[install steps](https://github.com/BorjaOuterelo/wikianywhere/blob/main/docs/deployment.md#1-prepare) show.
Then, in its folder, copy `.env.example` to `.env`.

In `.env`, set:

- `VAULT_PATH`: the vault folder, such as `/volume1/notes/brain`. Create it first.
  Otherwise Docker creates it for the root user, and wikianywhere can't write to it.
- `PUID` and `PGID`: the numbers that `id` prints for the user who owns that folder.

wikianywhere creates files that only this user can read. If you also open the vault
through a network share, sign in to the share as the same user.

**Existing vault?** Back it up first. `init` adds the wiki folders and some Obsidian
settings, and stops if a file is already in the way. Claude can use only the folders
in `WIKIANYWHERE_FOLDERS`, so your other notes stay private.

**Several wikis?** To keep subjects such as bikes and finances apart, list them in
`WIKIANYWHERE_WIKIS`. Each one becomes a folder inside `VAULT_PATH`. See
[several wikis](https://github.com/BorjaOuterelo/wikianywhere/blob/main/docs/configuration.md#several-wikis).

## 2. Create the password and the wiki

```sh
docker compose pull wikianywhere
docker compose run --rm wikianywhere hash-password
```

The first command downloads the ready-made image, for Intel, AMD and ARM machines. To build it
yourself instead, run `docker compose build`.

Use a long password that you don't use elsewhere; this page will be on the internet.
Put the hash in `WIKIANYWHERE_PASSWORD_HASH` in `.env`. Then:

```sh
docker compose run --rm wikianywhere init
docker compose run --rm wikianywhere doctor
```

## 3. Choose a public address

The two tunnels need no open port on your router. If your NAS already serves other sites, its
own reverse proxy is simpler. Don't publish port 8765 yourself: it speaks plain HTTP.

### Tailscale Funnel: no domain needed

1. Create a [Tailscale](https://tailscale.com) account. In the admin console, turn on
   MagicDNS and HTTPS certificates. Then open Access controls and choose
   [Add Funnel to policy](https://tailscale.com/kb/1223/funnel).
2. Create an auth key and put it in `TS_AUTHKEY`.
3. Set `WIKIANYWHERE_PUBLIC_URL` to `https://wikianywhere.YOUR-TAILNET.ts.net`.
4. Run `docker compose --profile tailscale up -d`.

The first certificate can take a few minutes. The key is used once, so you can remove
it from `.env` afterwards.

### Cloudflare Tunnel: your own domain

1. In Cloudflare's dashboard, create a tunnel. Add a public hostname, such as
   `wiki.example.com`, with the service `http://wikianywhere:8765`.
2. Put the tunnel's token in `TUNNEL_TOKEN`.
3. Set `WIKIANYWHERE_PUBLIC_URL` to `https://wiki.example.com`.
4. Run `docker compose --profile cloudflare up -d`.

Cloudflare decrypts the traffic on its way through. Don't put Cloudflare Access or a
bot challenge in front of this hostname, because Claude can't pass them.

### Your own reverse proxy

Forward to `127.0.0.1:8765`, end HTTPS at the proxy and keep the original `Host`
header. wikianywhere refuses requests for other hosts. Your router must send port 443 to the
proxy.

On a Synology NAS with DSM 7:

1. Point a name such as `wiki.example.com` at your home address, and set
   `WIKIANYWHERE_PUBLIC_URL` to `https://wiki.example.com`.
2. In Control Panel → Login Portal → Advanced → Reverse Proxy, create a rule from HTTPS,
   `wiki.example.com`, port 443, to HTTP, `localhost`, port 8765.
3. In Control Panel → Security → Certificate, add a Let's Encrypt certificate for the name.
   This needs port 80 to reach the NAS. Then open Settings and choose it for the new rule.

The rule works as soon as you save it. To test at home first, create an access control profile
that allows only your home network, and choose it in the rule. claude.ai can't connect until
you remove it, because it calls from Anthropic's servers.

### Check it

Turn off Wi-Fi on your phone, then open both addresses in its browser:

- `https://YOUR-ADDRESS/healthz` must show `{"status":"ok"}`.
- `https://YOUR-ADDRESS/mcp` must show the error "Authentication required". Your notes are
  behind the sign-in.

## 4. Connect Claude

**claude.ai, Desktop and phone.** On claude.ai, open Settings → Connectors → Add custom
connector, and enter `https://YOUR-ADDRESS/mcp`. Don't leave out `/mcp`: the sign-in would
work, but Claude wouldn't find the wiki. A page from your server asks for your
password and whether this app may change notes. The connector then works in every app
where you use the same account. Your plan must allow custom connectors.

**Claude Code.** Either use the same connector, or add the server directly:

```sh
claude mcp add --transport http wiki https://YOUR-ADDRESS/mcp
```

Then run `/mcp` and sign in.

Skills over MCP are new, and some chats don't load them yet. The tools work everywhere,
and `get_workflow` gives Claude the same instructions. If Claude writes without following
the method, ask it to "read the wiki-add workflow first".

## 5. Open the vault in Obsidian

If you already use Syncthing, share the vault folder as usual. Otherwise start it here:

```sh
docker compose --profile syncthing up -d
```

Its settings page listens only on that machine. Reach it with
`ssh -L 8384:127.0.0.1:8384 YOUR-SERVER`, open <http://127.0.0.1:8384>, set a password,
and share the folder `/var/syncthing/vault` with your computer.

Before the first sync, copy [`stignore.example`](https://github.com/BorjaOuterelo/wikianywhere/blob/main/deploy/stignore.example) to
`.stignore` in the vault on every device. It keeps the server's working files, such as
the search index, out of the sync.

To avoid conflicts, let the server do the writing under `wiki/`:

- Read and browse freely, and put files for Claude in `raw/`.
- Small edits in Obsidian are fine. wikianywhere notices them and never overwrites them.
- In Claude Code, use the wikianywhere connection for writing instead of
  changing the synced copy. Two writers on two copies can create
  `sync-conflict` files.

## Back up

Syncing is not a backup: a deleted file is deleted everywhere. Include the vault in
your NAS's snapshots or backup job. The `state` volume holds the sign-ins, the search index and
the history for undo. If you lose it, connect Claude again; the wiki itself is complete without it.

## Upgrade

Read the [release notes](https://github.com/BorjaOuterelo/wikianywhere/releases) and get the
new files as the [upgrade steps](https://github.com/BorjaOuterelo/wikianywhere/blob/main/docs/deployment.md#upgrade) show. Then:

```sh
docker compose pull wikianywhere
docker compose run --rm wikianywhere doctor
docker compose --profile YOUR-PROFILE up -d
```

## Troubleshooting

Start with `docker compose logs wikianywhere` and `docker compose run --rm wikianywhere doctor`.

The log shows the method, path and result of each request, never keys, login links or notes.
When you connect an app, look for `POST /register 201`, `POST /token 200` and then `POST /mcp 200`.
If you see `POST / 404`, the address in the app is missing `/mcp` at the end.

| Symptom | Likely cause |
| --- | --- |
| Permission denied on `/vault` | `PUID` and `PGID` don't own `VAULT_PATH` |
| "not a wiki yet" | Run `init` |
| `/mcp` answers 421 | `WIKIANYWHERE_PUBLIC_URL` is not the address you use |
| Claude can't connect, but the address works at home | The address doesn't work from the internet |
| Sign-in says to wait | Five wrong passwords. Wait five minutes |
| Claude can read but not write | It was connected as read-only. Disconnect and connect again |
| "file changed" on every write | Something else, such as a sync tool, keeps editing that file |
