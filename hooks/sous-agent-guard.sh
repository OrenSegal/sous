#!/usr/bin/env bash
# PreToolUse hook for the Agent tool: refuse subagents on a denied model.
# Default denies "fable" (cost: long subagent fan-outs on it burned the quota);
# override with SOUS_AGENT_DENY_MODELS="a b" (space-separated, substring match), "" to disable.
# Exit 2 = block. Fails closed on unreadable input or a missing jq: a cost control that
# can't read its input must not quietly turn off. A model-less Agent call is fine.
set -uo pipefail
deny="${SOUS_AGENT_DENY_MODELS-fable}"
[[ -z $deny ]] && exit 0
input=$(cat)
model=$(printf '%s' "$input" | jq -r '.tool_input.model // ""' 2>/dev/null) || {
  echo "BLOCKED (sous): the agent guard can't read this call (invalid JSON or jq missing). Install jq, or set SOUS_AGENT_DENY_MODELS=\"\" to turn the check off." >&2
  exit 2
}
model=$(printf '%s' "$model" | tr '[:upper:]' '[:lower:]')
for d in $deny; do
  if [[ -n $model && $model == *"$d"* ]]; then
    echo "BLOCKED (sous): subagent model '$model' is denied. Omit model to use the session default, or pass another." >&2
    exit 2
  fi
done
exit 0
