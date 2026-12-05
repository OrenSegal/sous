---
description: Check that scoped is installed once, its db is writable and its MCP server answers
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/cli/scoped" doctor:*)
---

Run `"${CLAUDE_PLUGIN_ROOT}/cli/scoped" doctor` (the plugin does not put `scoped` on PATH). Show the FAIL and warn lines verbatim, then for each one give the
command or settings change that fixes it. Do not edit settings files yourself.
