---
description: Show which edits scoped blocked recently and what to change
argument-hint: "[--days=N]"
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/cli/scoped" report:*)
---

Run `"${CLAUDE_PLUGIN_ROOT}/cli/scoped" report $ARGUMENTS`. Summarize which files and which pairs of sessions collide
most, and apply the tuning guide at the end of the output to this project. Do not release
claims or change settings; propose and let the user decide.
