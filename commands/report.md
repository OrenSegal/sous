---
description: Show what the sous guard blocked recently and how to tune it, or another sous measurement
argument-hint: "[blocks|aftermath|constraints|drift] [--days=N]"
allowed-tools: Bash(sous report:*), Bash("${CLAUDE_PLUGIN_ROOT}/cli/sous" report:*)
---

Run `"${CLAUDE_PLUGIN_ROOT}/cli/sous" report $ARGUMENTS`. With no subcommand, or with `blocks`, group the
reasons into likely false positives and likely real attempts. Do not change the guard or its test tables;
propose the `check 0` or `check 2` row for each case and let the user decide. For `aftermath`, `constraints`
or `drift`, give the numbers as printed and say when n is too small for a rate.
