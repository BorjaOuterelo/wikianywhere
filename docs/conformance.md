# Conformance with claude-obsidian

Using the wiki through wikiport should give the same result as using claude-obsidian
next to the vault. These checks hold us to that. They read upstream's own files from the
pinned submodule, so an upgrade brings new expectations with it.

| What | How | Where |
| --- | --- | --- |
| The core we ship | Upstream's whole test suite, run with our Python. CI also compares the packaged core with the submodule, file by file | `make test-core` |
| Search | Upstream's 14 labeled queries go through `search_wiki`. Every ranking must equal the one from upstream's evaluator | `make test` |
| Lint | `lint_wiki` must report the same findings as upstream's engine on its broken vault and its sample vault | `make test` |
| Writes | Upstream's adversarial transactions: the hostile ones are refused, and the honest ones give the same page and source record | `make test` |
| Skills | Upstream's rules for trust boundaries and narrow triggers run against our adapted skills | `make test` |
| Skill changes | A hash of each upstream skill shows when ours needs another review | `make test` |
| Behavior | Upstream's three forward scenarios with a real Claude, including prompt injections | `make eval` |

## Differences on purpose

- After a page changes, upstream's search skips the old passage until someone rebuilds the
  index. wikiport rebuilds it, because nobody is there to do it by hand.
- Skills use tools instead of shell commands, and work on one source at a time.
- `wiki-retrieve` and `wiki-cli` aren't served. The server keeps the index fresh itself,
  and its read tools replace reading through the Obsidian app.
- Setup and adoption (`init`, `adopt`), Git checkpoints and recovery belong to the owner of
  the server, not to a chat.
- Upstream's prompt evaluation packet scores answers about its own skill files, so it
  doesn't apply to ours. The forward scenarios cover the same risks.

Passing scenarios show that a model behaved well in those runs. They don't prove that it
always will.
