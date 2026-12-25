# Conformance with claude-obsidian

This page is about the engine `claude-obsidian`. The engine `plain` has
[tests of its own](engines.md#check-it), which every engine must pass.

Using the wiki through wikianywhere should give the same result as using claude-obsidian
next to the vault. These checks hold us to that. They read upstream's own files from the
pinned submodule, so an upgrade brings new expectations with it.

| What | How | Where |
| --- | --- | --- |
| The core we ship | Upstream's whole test suite, run with our Python. CI also compares the packaged core with the submodule, file by file | `make test-core` |
| Functional tests | 176 of upstream's own tests, run with our tools in place of upstream's functions. Each request also goes to the original on a copy of the vault, and both must accept or refuse it and leave the same files. All run again on a server with a second wiki, which must stay untouched | `make test` |
| Evidence | Upstream's rules for accepted claims, independent sources and contradictions, sent as a chat would | `make test` |
| Search | Upstream's 14 labeled queries go through `search_wiki`. Every ranking must equal the one from upstream's evaluator | `make test` |
| Lint | `lint_wiki` must report the same findings as upstream's engine on its broken vault and its sample vault | `make test` |
| Writes | Upstream's adversarial transactions: the hostile ones are refused, and the honest ones give the same page and source record | `make test` |
| Skills | Upstream's rules for trust boundaries and narrow triggers run against our adapted skills | `make test` |
| Skill changes | A hash of each upstream skill shows when ours needs another review | `make test` |
| Behavior | Upstream's three forward scenarios with a real Claude, including prompt injections, and nine of ours: a canvas, a mode switch, a log fold, and six where Claude must choose between several wikis | `make eval` |

## What the functional tests cover

They come from the eight upstream test files whose functions have a tool: workflows,
transactions, ledgers, lint, canvas references, capture and the two for filing modes. A test
that can't work through a tool is listed with its reason in
[`not_applicable.toml`](../tests/conformance/not_applicable.toml): most of those test locks,
crash recovery, the capture queue or a helper function. Everything else runs, so a test that
upstream adds later is included without anyone remembering to do it.

Upstream's other files test its installer, releases, hooks, local AI models and similar
parts that have no tool. `make test-core` runs them all against the core we ship.

## Differences on purpose

- After a page changes, upstream's search skips the old passage until someone rebuilds the
  index. wikianywhere rebuilds it, because nobody is there to do it by hand: soon after a
  change, or at the latest when someone searches. While other changes are being written for
  more than ten seconds, a search uses the index as it is.
- Changes that arrive together wait their turn. Upstream refuses one after ten seconds.
- Applying the same preview twice returns the first receipt, even if a file has changed
  since. Upstream refuses then. A phone can lose a reply, and nothing is written twice.
- The server writes the log entry, the ledgers and the preconditions, and picks the ID and
  the time of each operation.
- Skills use tools instead of shell commands, and work on one source at a time.
- `wiki-retrieve` and `wiki-cli` aren't served. The server keeps the index fresh itself,
  and its read tools replace reading through the Obsidian app.
- Setup and adoption (`init`, `adopt`), Git checkpoints and recovery belong to the owner of
  the server, not to a chat.
- Upstream's prompt evaluation packet scores answers about its own skill files, so it
  doesn't apply to ours. The forward scenarios cover the same risks.

Passing scenarios show that a model behaved well in those runs. They don't prove that it
always will.
