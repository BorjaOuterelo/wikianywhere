# 5. Serve several wikis as separate vaults

Status: accepted · 2026-12-25

## Context

People want to keep subjects apart, such as bikes, finances and home. claude-obsidian does
this with one vault for each: a command works on one vault, and nothing is shared. Until now
that took one wikianywhere server, address and connection for each vault.

## Decision

One server can hold several vaults, listed in `WIKIANYWHERE_WIKIS`. Tools take the name of
one wiki, and the name is required, so a forgotten one can't send a change to a default.
Each wiki has its own core, search index and pending previews.

`search_wiki` is the exception. Without a name it searches every wiki, because Claude needs a
way to find the right one. It takes the best passage of each wiki, then the second best, and
so on. Scores depend on the other pages in an index, so between wikis they are only a hint:
they order passages of the same rank, and never hide a wiki that has a match.

## Consequences

- A change, an approval and a filing mode belong to one wiki. Upstream's tests run a second
  time on a server with two wikis, and the other one must stay untouched.
- The approval that a person sees names the wiki that will change.
- One sign-in covers all the wikis. This separates subjects, not access.
- With one wiki, nothing changes: the tools have no extra parameter.
