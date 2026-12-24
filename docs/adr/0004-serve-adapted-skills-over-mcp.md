# 4. Serve adapted skills over MCP

Status: accepted · 2026-12-24

## Context

The upstream skills tell Claude to run `python3 "$CORE" ...`. Over MCP there is
no shell on the server, so the text can't be served unchanged.

## Decision

Maintain adapted copies whose steps call wikianywhere's tools. Record the hash of
each upstream original and fail the tests when it changes.

## Consequences

- The instructions and the tools they use ship and version together.
- Upgrading the core requires a person to review changed skills.
- Clients without MCP skill support get the same text from `get_workflow`.
