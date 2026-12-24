# Configuration

Settings are environment variables. With Docker Compose, put them in `.env`; the
[example file](../.env.example) explains the ones that Compose adds. An unknown
`WIKIANYWHERE_` variable stops the server, so a typo can't go unnoticed.

| Variable | Default | Meaning |
| --- | --- | --- |
| `WIKIANYWHERE_VAULT` | `vault` | The vault folder. `/vault` in the container |
| `WIKIANYWHERE_STATE_DIR` | `state` | Sign-ins, outside the vault. `/state` in the container |
| `WIKIANYWHERE_PUBLIC_URL` | `http://127.0.0.1:PORT` | The address people use, without `/mcp`. Must be `https://` unless it is this machine |
| `WIKIANYWHERE_PASSWORD_HASH` | | Output of `hash-password` |
| `WIKIANYWHERE_PASSWORD_HASH_FILE` | | A file with that hash, such as a Docker secret |
| `WIKIANYWHERE_TOKEN_HASH` | | Output of `create-token`, for apps without a browser |
| `WIKIANYWHERE_TOKEN_HASH_FILE` | | A file with that hash |
| `WIKIANYWHERE_FOLDERS` | `wiki,inbox,.raw` | Top-level folders Claude may use. Must include `wiki` |
| `WIKIANYWHERE_ALLOWED_REDIRECTS` | | Extra OAuth return addresses, separated by commas. Claude's are built in |
| `WIKIANYWHERE_HOST` | `127.0.0.1` | The address to listen on. `0.0.0.0` in the container |
| `WIKIANYWHERE_PORT` | `8765` | The port to listen on |

`serve` needs a password hash or a token hash. There is no way to turn sign-in off.

## Commands

With Docker, write `docker compose run --rm wikianywhere COMMAND`.

| Command | Purpose |
| --- | --- |
| `serve` | Serve over HTTP, with sign-in. The container runs this |
| `stdio` | Serve a local app over standard input and output, without sign-in |
| `init` | Add the wiki folders to a new or existing vault. Existing files are kept |
| `doctor` | Check the settings and the vault |
| `hash-password` | Hash the password for the login page |
| `create-token` | Create a token and its hash |
| `disconnect-all` | Cancel the access of every app that signed in with the password |

## Sign-in

An app stays connected for 60 days after its last use. Five wrong passwords within
five minutes pause new sign-ins for everyone until that window has passed; connected
apps are not affected.

The static token has read and write access and doesn't expire. Send it as
`Authorization: Bearer TOKEN`. To replace it, change the hash and restart.

If you lose a device, change the password hash, restart, and run `disconnect-all`.
