---
description: List every worktree of this repo with its branch, state, tests, blocks and claims
argument-hint: "[--base REF]"
allowed-tools: Bash(sous fleet:*), Bash("${CLAUDE_PLUGIN_ROOT}/bin/sous" fleet:*)
---

Substitute only the flags named in argument-hint into `$ARGUMENTS`. If it holds anything else (a path, `;`, `&`, `|`, `$`, a backtick, a newline), do not run the command; tell the user.

Run `"${CLAUDE_PLUGIN_ROOT}/bin/sous" fleet $ARGUMENTS` in the project root and show the table. Point out worktrees
that are dirty, far behind, have no test log, or have guard blocks. It is read-only; do
not prune, remove or switch worktrees unless the user asks.
