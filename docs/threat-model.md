# Threat model

wikianywhere puts private notes behind a public address and lets a language model change
them. This page says what that risks, what protects you and what doesn't.

## What we protect

1. Notes stay readable only by the owner and the apps they approve.
2. Notes are not lost or silently changed.
3. The machine that runs wikianywhere stays out of reach.

## Who might attack

| Attacker | Example |
| --- | --- |
| Anyone on the internet | Scans the address, guesses passwords, sends odd requests |
| A malicious website | Tricks the owner's browser into approving access |
| The author of a source | Hides instructions for Claude in an article |
| Someone with an old device | Still holds a valid sign-in |

## Protections

**Strangers**

- Every MCP request needs a token. The server doesn't start without a credential.
- The password hash uses scrypt, and tokens are stored only as SHA-256 hashes.
- Password checks run one at a time and pause after five failures. The limit is global
  because a tunnel hides who is calling. A stranger can therefore block new sign-ins,
  but not the apps that are already connected.
- Requests above 64 KiB are refused on every page that works without a token.
- Requests for an unexpected host are refused, which stops DNS rebinding.
- Only `/healthz`, the OAuth endpoints and the login page answer without a token. They
  reveal nothing about the vault.

**Malicious websites**

- Only Claude's return address, loopback addresses and those you add can register, so a
  stolen code can't be sent elsewhere. PKCE is required, and a code works once.
- The login page names the app's return address, can't be framed and runs no scripts.
- A loopback address belongs to some program on your own computer, and its name could be
  false. Approve only a sign-in that you just started.

**Hostile sources: prompt injection**

- The skills and server instructions tell Claude to treat notes as data. This helps, but
  no instruction can guarantee it.
- What an injected instruction could do is limited: no tool deletes a file, runs a
  command, reaches the internet or leaves the allowed folders. Raw sources can't be
  changed.
- Writing takes a preview and a separate call. Claude's apps can ask you to approve
  `apply_change` each time. Keep that on if you ingest text you don't trust.
- **What remains:** Claude may have other tools in the same chat, such as web access. A
  hostile note could try to make it send your notes elsewhere. Connect as read-only, or
  turn other tools off, when you work with untrusted sources.

**Lost devices**

- Access tokens last an hour. Refresh tokens change on each use, and reusing an old one
  ends that sign-in.
- `wikianywhere disconnect-all` cancels the access of every app that signed in.

**Damage by mistake**

- Changes are applied by claude-obsidian's transactions: all files or none, and only if
  no file has changed since the preview.
- A capture can only copy from `inbox/`, and the copy is named after its own hash.
- Paths are checked against the allowed folders. Hidden files, symbolic links and special
  files are refused.
- The container has no root, no capabilities and a read-only disk.

## Not protected

- **The content Claude reads** is sent to Anthropic under your account's terms.
- **Your tunnel provider.** Cloudflare can see the traffic. Tailscale Funnel passes it on
  encrypted, and HTTPS ends in your own container.
- **The machine itself.** Its administrators can read the vault, which is not encrypted.
- **One wiki from another.** Several wikis on one server share one sign-in. An app that you
  connect can read them all, so a hostile note in one could ask for text from another. Run a
  second server for notes that need their own access.
- **Lost files.** wikianywhere is not a backup.
- **The `stdio` command** has no sign-in. It trusts the user who starts it.

Report a vulnerability as described in the [security policy](../SECURITY.md).
