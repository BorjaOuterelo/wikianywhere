# 2. Embed a single-owner OAuth server

Status: accepted · 2026-12-24

## Context

Claude signs in to remote servers with OAuth, or sends a fixed token in a header.
The MCP Python SDK recommends a separate authorization server for new projects.
For one person with a NAS, running an identity provider next to a note server is
more to deploy, patch and get wrong.

## Decision

Use the SDK's embedded authorization server for the protocol: discovery, client
registration, PKCE and token endpoints. wikianywhere adds storage and one consent
page protected by the owner's password. A static bearer token is available for
clients that can't open a browser.

## Consequences

- Setup needs one password and no other service.
- We own the login page, so it needs careful tests and rate limits.
- The SDK may retire the embedded server. The provider sits behind one module so
  an external identity provider can replace it.
