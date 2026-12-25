# Upgrading claude-obsidian

The core is a Git submodule pinned to a release. We never edit it. Fixes for the core
belong [upstream](https://github.com/AgriciDaniel/claude-obsidian).

1. Read the upstream changelog, then check out the new tag:

   ```sh
   git -C vendor/claude-obsidian fetch --depth 1 origin tag vX.Y.Z
   git -C vendor/claude-obsidian checkout vX.Y.Z
   ```

2. Run `make check` and `make test-core`. A changed command, format or rule fails there.
3. If `test_adapted_skills_match_the_upstream_version_they_were_reviewed_against` fails,
   compare the upstream skill with ours in `src/wikianywhere/engines/claude_obsidian/skills/`. Bring over changes to the
   method, but not steps that need a shell. The hash covers the skill's
   whole folder: copy the new one from the failed test into `upstream.json`, with the version.
4. Run `make eval` and read the answers.
5. Commit it as `build(core): upgrade claude-obsidian to vX.Y.Z`. Use `feat` or `fix`
   instead if users will notice.
