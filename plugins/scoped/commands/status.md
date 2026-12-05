---
description: Show every active scoped file claim, and which one is yours
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/cli/scoped" status:*)
---

Run `"${CLAUDE_PLUGIN_ROOT}/cli/scoped" status`. Call it by that path: the plugin does not put `scoped` on PATH. Do not
search the filesystem for it. Show the table as is. Then say which claims belong to this session
(its id was given to you at session start as the scoped session_id; the table shows the
first 8 characters) and which belong to other sessions. Do not release anything.
