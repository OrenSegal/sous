#!/usr/bin/env bash
# Table tests for hooks/fast-gates.sh: before `git commit` / `git push` it runs
# each `fast:` line of .brigade/config.yaml and blocks (exit 2) on a failure.
# Throwaway git repos only; never the real checkout.
# Runs on bash 3.2 (no mapfile / declare -A).
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOOK="${FAST_GATES_HOOK:-$HERE/../hooks/fast-gates.sh}"  # override to test another revision
case "$HOOK" in /*) ;; *) HOOK="$PWD/$HOOK" ;; esac
WORK=$(mktemp -d "${TMPDIR:-/tmp}/sous-fast.XXXXXX") || exit 1  # macOS bare mktemp ignores TMPDIR
trap 'rm -rf "$WORK"' EXIT
unset CLAUDE_PROJECT_DIR
pass=0
fail=0

# $1 = repo dir, $2 = config.yaml body. A repo with one commit and that config.
repo() {
  mkdir -p "$1/.brigade" && printf '%s\n' "$2" >"$1/.brigade/config.yaml"
  (cd "$1" && git init -q && git add -A && git -c user.email=t@example.invalid -c user.name=t commit -qm init) >/dev/null 2>&1
}
# $1 = expected exit, $2 = repo dir, $3 = command text, $4 = text stdout+stderr must hold ('' for none)
check() {
  local want="$1" dir="$2" cmd="$3" needle="$4" got out
  out=$(cd "$dir" && jq -cn --arg c "$cmd" '{tool_input:{command:$c}}' | perl -e 'alarm 30; exec @ARGV' "$BASH" "$HOOK" 2>&1)
  got=$?
  if [ "$got" = "$want" ] && { [ -z "$needle" ] || printf '%s' "$out" | grep -qF -- "$needle"; }; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
    printf 'FAIL want=%s got=%s :: %s (in %s)\n%s\n' "$want" "$got" "$cmd" "${dir#"$WORK"/}" "$out" >&2
  fi
}

# The gate fails while planted.bad exists, as a linter fails on a planted violation.
repo "$WORK/r1" 'stacks:
  core:
    fast: test ! -e planted.bad
    verify: false'

# 1. A clean tree: commit and push pass.
check 0 "$WORK/r1" 'git commit -m x' ''
check 0 "$WORK/r1" 'git push origin main' ''

# 2. A failing fast command blocks commit and push with exit 2 and names the gate.
touch "$WORK/r1/planted.bad"
check 2 "$WORK/r1" 'git commit -m x' 'Fast gate failed: test ! -e planted.bad'
check 2 "$WORK/r1" 'git add -A && git commit -m x' 'Fast gate failed'
check 2 "$WORK/r1" 'git -C . push -u origin topic' 'Fast gate failed'

# 3. Commands that are not commit or push never run the gates, even when they would fail.
check 0 "$WORK/r1" 'git status' ''
check 0 "$WORK/r1" 'ls -la' ''
check 0 "$WORK/r1" 'echo git commit-tree' ''
rm "$WORK/r1/planted.bad"

# 4. A gate whose program is missing here is skipped with a "not run here" note, exit 0.
#    The program after a leading `cd dir &&` counts too.
repo "$WORK/r2" 'stacks:
  ios:
    fast: sous-no-such-program lint --quiet
  web:
    fast: cd web && sous-no-such-linter .'
check 0 "$WORK/r2" 'git commit -m x' 'not run here (program missing): sous-no-such-program lint --quiet; cd web && sous-no-such-linter .;'

# A quoted value runs without its quotes; a missing config is a no-op.
repo "$WORK/r3" 'stacks:
  core:
    fast: "test -e .brigade/config.yaml"'
check 0 "$WORK/r3" 'git commit -m x' ''
repo "$WORK/r4" ''
rm "$WORK/r4/.brigade/config.yaml"
check 0 "$WORK/r4" 'git commit -m x' ''

# The docs that ship the hook say what it reads, and the template keeps every `fast` on one line.
B="$HERE/../plugins/brigade"
for f in "$B/README.md" "$B/templates/config.yaml"; do
  if grep -q 'fast-gates\.sh' "$f" && grep -qi 'one line' "$f"; then pass=$((pass + 1)); else
    fail=$((fail + 1)); printf 'FAIL %s does not name fast-gates.sh and the one-line rule\n' "${f#"$HERE"/../}" >&2
  fi
done
bad=$(sed -nE 's/^[[:space:]]+fast:[[:space:]]*//p' "$B/templates/config.yaml" | grep -E '^([>|].*)?$' || true)
if [ -z "$bad" ] && grep -qE '^[[:space:]]+fast:' "$B/templates/config.yaml"; then pass=$((pass + 1)); else
  fail=$((fail + 1)); printf 'FAIL templates/config.yaml has an empty or multi-line fast: %s\n' "$bad" >&2
fi

printf 'fast-gates: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
