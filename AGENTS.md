# Rules for coding agents

wikianywhere serves a [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian) wiki to
Claude as a remote MCP server. [CONTRIBUTING.md](CONTRIBUTING.md) has the setup, the map of the
code and the rules for everyone. Read it first. This page adds what agents often get wrong.

## Limits

- Never edit `vendor/claude-obsidian/`. If the core is wrong, say so and propose a fix upstream.
- Keep the server thin. The core decides how notes are written, checked and searched. We decide
  only who may ask, and when to run it. List every other difference in
  [docs/conformance.md](docs/conformance.md).
- Don't weaken or skip a conformance test to make it pass.
- Don't add a tool, a setting or a dependency without asking first.
- Never put a real password, token, server address or private note in code, tests or examples.
- Pushing, merging, releasing and changing a running server are the maintainer's decisions. Ask.

## Tests

- Write the test first and see it fail for the right reason.
- Name the mistake a test would catch. If nothing comes to mind, don't write it.
- Use the real core and a temporary vault, not mocks. The fixtures are in `tests/conftest.py`.
- Run the file you are working on with `uv run pytest tests/test_search.py`, and `make check`
  once at the end.
- `make eval` runs a real Claude and uses the maintainer's plan. Ask before running it.
- Hard disks in a NAS can be 50 times slower than a laptop. Measure there before you call
  something fast, in a temporary container with made-up notes.

## Text

- Write short sentences and plain words. Many readers aren't native English speakers.
- Tool descriptions and error messages are read by Claude. Say what to do next.
- Changing a setting, tool or command also means changing its documentation. Tests check that.

## Commits

- One idea in each commit and pull request, with a
  [Conventional Commit](https://www.conventionalcommits.org) title. The title decides the next
  version, so use `feat` and `fix` only for changes that users notice.
- Never edit a version number or `CHANGELOG.md`. [The release process](docs/releasing.md) does.
- In a pull request, say what you ran and what you saw, and what you couldn't check.
