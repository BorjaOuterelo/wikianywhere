# Contributing

Thank you for helping. For anything larger than a small fix, please open an issue first,
so that nobody builds something we can't merge.

## Set up

You need Git, make and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/BorjaOuterelo/wikianywhere
cd wikianywhere
make setup
make check
```

`make check` runs style, types and tests. CI adds more Python versions, the package and the image,
and after merging also macOS. `make format` fixes most style
problems.

## Where things are

| Path | Contents |
| --- | --- |
| `src/wikianywhere/` | The server. [The design](docs/design.md) explains each module |
| `src/wikianywhere/engines/plain/` | Our own engine. It takes nothing from claude-obsidian |
| `src/wikianywhere/engines/claude_obsidian/` | The engine that runs claude-obsidian, with its skills |
| `src/wikianywhere/skills/` | Skills that work with every engine |
| `examples/engine/` | An engine to copy. [The guide](docs/engines.md) explains it |
| `tests/` | Tests, laid out like the source |
| `evals/` | Scenarios for a real Claude: `make eval` and `make eval-engines` |
| `scripts/` | A speed comparison of engines, and a trial of the image before a release |
| `vendor/claude-obsidian/` | The core, pinned and [never edited](docs/upgrading-the-core.md) |
| `docs/conformance.md` | How we stay [true to claude-obsidian](docs/conformance.md) |
| `plugin/` | The Claude Code plugin |
| `deploy/` | Files that `compose.yaml` uses |

## Changes

- Start with a failing test. Tests use the real core and a real vault in a temporary
  folder, not mocks.
- Keep one idea in each pull request.
- Name commits and pull requests as [Conventional Commits](https://www.conventionalcommits.org):
  `fix(search): handle empty queries`. The title becomes the changelog entry.
- `plain` follows [Karpathy's pattern](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)
  and what Anthropic publishes. A test fails if text or code from claude-obsidian gets into it.
- Record a decision that is hard to reverse as an [ADR](docs/adr/README.md).
- If you change what is reachable without a token, or what a tool can touch, update the
  [threat model](docs/threat-model.md).
- Write for a reader who isn't a native English speaker: short sentences and plain words.
- Code written with AI help is welcome. You are responsible for it, so read it first.
  Agents follow [AGENTS.md](AGENTS.md).

wikianywhere stays small on purpose. New tools need a strong reason, because every tool costs
context in every chat.

By contributing you agree to the [MIT license](LICENSE) and the
[code of conduct](CODE_OF_CONDUCT.md).
