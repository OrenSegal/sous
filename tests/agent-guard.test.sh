#!/usr/bin/env bash
# Table test for hooks/sous-agent-guard.sh. Runs on bash 3.2.
set -uo pipefail
HOOK="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../hooks/sous-agent-guard.sh"
fail=0
check() { # want-exit, json, [deny override]
  local got
  if [ $# -ge 3 ]; then printf '%s' "$2" | SOUS_AGENT_DENY_MODELS="$3" bash "$HOOK" >/dev/null 2>&1; else printf '%s' "$2" | bash "$HOOK" >/dev/null 2>&1; fi
  got=$?
  [ "$got" = "$1" ] || { echo "FAIL want=$1 got=$got :: $2 [${3-}]" >&2; fail=1; }
}
check 2 '{"tool_input":{"model":"fable"}}'
check 2 '{"tool_input":{"model":"claude-fable-5-2"}}'
check 2 '{"tool_input":{"model":"FABLE"}}'
check 0 '{"tool_input":{"model":"opus"}}'
check 0 '{"tool_input":{"subagent_type":"Explore"}}'
check 2 'not json'
check 2 '{"tool_input":{"model":{"x":"fable"}}}'
check 0 '{}'
check 0 'not json' ''
check 0 '{"tool_input":{"model":"fable"}}' ''
check 2 '{"tool_input":{"model":"haiku"}}' 'haiku fable'
[ $fail = 0 ] && echo "agent-guard: ok"
exit $fail
