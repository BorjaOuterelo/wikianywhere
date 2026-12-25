# Rules for coding agents

wikianywhere serves a wiki of Markdown files to Claude as a remote MCP server. An
[engine](docs/engines.md) decides how the wiki is kept. [CONTRIBUTING.md](CONTRIBUTING.md) has the
setup, the map of the code and the rules for everyone. Read it first. This page adds what agents
often get wrong.

## Limits

- Never edit `vendor/claude-obsidian/`. If its core is wrong, say so and propose a fix upstream.
- Keep the server free of engine details. An engine decides how pages are searched, checked and
  changed. The server decides who may ask.
- `plain` takes no code or text from claude-obsidian. A test compares them.
- Where the engine `claude-obsidian` differs from the original, list it in
  [docs/conformance.md](docs/conformance.md).
- Don't weaken or skip a conformance test to make it pass.
- The plugin installs nothing and adds no server, or Claude's directory refuses it.
- Don't add a tool, a setting or a dependency without asking first.
- Never put a real password, token, server address or private note in code, tests or examples.
- Pushing, merging, releasing and changing a running server are the maintainer's decisions. Ask.

## Tests

- Write the test first and see it fail for the right reason.
- Name the mistake a test would catch. If nothing comes to mind, don't write it.
- Use real engines and a temporary wiki, not mocks. The fixtures are in `tests/conftest.py`.
- Run the file you are working on with `uv run pytest tests/test_search.py`, and `make check`
  once at the end.
- `make eval` and `make eval-engines` run a real Claude and use the maintainer's plan. Ask first.
- Hard disks in a NAS can be 50 times slower than a laptop. Measure there before you call
  something fast, in a temporary container with made-up notes.

## Text

- Write short sentences and plain words. Many readers aren't native English speakers.
- Tool descriptions, skills and error messages are read by Claude. Say what to do next.
- Changing a setting, tool or command also means changing its documentation. Tests check that.

## Commits

- One idea in each commit and pull request, with a
  [Conventional Commit](https://www.conventionalcommits.org) title. The title decides the next
  version, so use `feat` and `fix` only for changes that users notice.
- Never edit a version number or `CHANGELOG.md`. [The release process](docs/releasing.md) does.
- In a pull request, say what you ran and what you saw, and what you couldn't check.
