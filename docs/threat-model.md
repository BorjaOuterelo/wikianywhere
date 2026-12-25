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
- What an injected instruction could do is limited: no tool runs a command, reaches the internet or leaves the allowed folders. Sources can't be
  changed. With `plain`, a page can be deleted, and that can be undone for 90 days.
- Writing takes a preview and a separate call. Claude's apps can ask you to approve
  `apply_change` each time. Keep that on if you ingest text you don't trust.
- With `plain`, Claude follows `wiki/rules.md` in every chat, so a hostile source could try to
  change it. Such a change can contain nothing else, its preview shows the whole new text, and
  Claude must get a clear yes. The rules decide only how pages are written and organized, never
  what Claude may do. Read a change of the rules before you approve it.
- **What remains:** Claude may have other tools in the same chat, such as web access. A
  hostile note could try to make it send your notes elsewhere. Connect as read-only, or
  turn other tools off, when you work with untrusted sources.

**Lost devices**

- Access tokens last an hour. Refresh tokens change on each use, and reusing an old one
  ends that sign-in.
- `wikianywhere disconnect-all` cancels the access of every app that signed in.

**Damage by mistake**

- A change is made completely or not at all, also in a power cut, and only if no file has changed
  since the preview. `plain` does this with its own record of each change, and `claude-obsidian` with
  its transactions.
- `plain` can undo changes for 90 days. That history is in the state folder. It is not a backup.
- Paths are checked against the allowed folders. Hidden files, symbolic links and special
  files are refused.
- The container has no root, no capabilities and a read-only disk.

**Engines from others**

- An engine is code that runs inside the server. It can read the notes and the sign-ins. No test
  can prove that it is honest, so install one only if you trust its author.
- The server imports only the engine that you name, never one that is merely installed.
- claude-obsidian runs in a process of its own, without the server's secrets.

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
