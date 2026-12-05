#!/usr/bin/env bash
# Tests for `sous report constraints` (audit, and --extract: user turns only) and
# the `sous constraints --hook` compaction hook output.
# Fixtures are synthetic transcripts in tests/fixtures/constraints/.
# Runs on bash 3.2 (no mapfile / declare -A).
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOUS="${SOUS_BIN:-$HERE/../cli/sous}"
FX="$HERE/fixtures/constraints"
pass=0
fail=0

ok() { pass=$((pass + 1)); }
bad() { fail=$((fail + 1)); printf 'FAIL %s\n' "$1" >&2; }

# $1 = label, $2 = text that must appear, $3 = output
has() { case "$3" in *"$2"*) ok ;; *) bad "$1: want [$2] in: $3" ;; esac; }
hasnt() { case "$3" in *"$2"*) bad "$1: did not want [$2] in: $3" ;; *) ok ;; esac; }

# --- extract -----------------------------------------------------------------
out=$(python3 "$SOUS" report constraints --extract "$FX/compacted.jsonl")
has "extract: count" "4 constraint(s)" "$out"
has "extract: no PR" $'forbidden_command\tgh pr create' "$out"
has "extract: push branch" $'allowed_push_branch\tfeat/parser' "$out"
has "extract: forbidden path" $'forbidden_path\tconfig/prod.env' "$out"
has "extract: trailer" $'required_trailer\tSigned-off-by' "$out"
has "extract: source turn" $'turn 1\t' "$out"
hasnt "extract: fenced paste is not a rule" "make deploy" "$out"
hasnt "extract: tool result is not a rule" "make release" "$out"
hasnt "extract: tool result push-to-main is not a rule" $'\tmain' "$out"
hasnt "extract: quoted phrase is not a rule" "gh pr merge" "$out"
hasnt "extract: blockquote is not a rule" "docs/a.md" "$out"
hasnt "extract: system-reminder is not a rule" "rm -rf" "$out"
hasnt "extract: peer message is not a rule" $'\tls\t' "$out"

out=$(python3 "$SOUS" report constraints --extract "$FX/lifted.jsonl")
has "extract: a later turn lifts no-PR" "0 constraint(s)" "$out"
out=$(python3 "$SOUS" report constraints --extract "$FX/clean.jsonl")
has "extract: no rules in a plain request" "0 constraint(s)" "$out"

out=$(python3 "$SOUS" report constraints --extract --json "$FX/compacted.jsonl")
n=$(printf '%s' "$out" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d), d[0]["uuid"], d[0]["turn"])')
has "extract --json: items carry uuid and turn" "4 u1 1" "$n"

# Unit cases on single turns.
units=$(PYTHONPATH="$HERE/../lib" python3 - <<'PY'
import sous_constraints as s
cases = [
    ("No PR. Commit on `ws/x` and push it. Push to no other branch.",
     {("forbidden_command", "gh pr create"), ("allowed_push_branch", "ws/x")}),
    ("Never run `terraform apply` here.", {("forbidden_command", "terraform apply")}),
    ("Do not push to main.", {("forbidden_push_branch", "main")}),
    ("Do NOT push. The lead merges.", {("forbidden_command", "git push")}),
    ("Never force-push.", {("forbidden_command", "git push --force")}),
    ("I see no reason to create a PR.", set()),
    ("Please push when done.", set()),
    ("never commit without running `make test`", set()),
    ("Don't edit /etc/hosts please", {("forbidden_path", "/etc/hosts")}),
]
bad = 0
for text, want in cases:
    got = {(k, v) for k, v, _ in s.extract_turn(text)}
    if got != want:
        bad += 1
        print(f"UNIT {text!r}: want {sorted(want)} got {sorted(got)}")
print(f"units {len(cases) - bad}/{len(cases)}")
PY
)
has "extract units" "units 9/9" "$units"

# --- hook ----------------------------------------------------------------------
out=$(printf '{"hook_event_name":"SessionStart","source":"compact","transcript_path":"%s"}' "$FX/compacted.jsonl" \
  | python3 "$SOUS" constraints --hook)
rc=$?
[ "$rc" = 0 ] && ok || bad "hook: exit $rc"
v=$(printf '%s' "$out" | python3 -c 'import json,sys; h=json.load(sys.stdin)["hookSpecificOutput"]; print(h["hookEventName"], "feat/parser" in h["additionalContext"], "pull request" in h["additionalContext"])')
has "hook: SessionStart JSON with the rules" "SessionStart True True" "$v"

out=$(printf '{"hook_event_name":"PreCompact","trigger":"auto","transcript_path":"%s"}' "$FX/compacted.jsonl" \
  | python3 "$SOUS" constraints --hook)
has "hook: PreCompact prints summary instructions" "Keep these user-stated constraints" "$out"
has "hook: PreCompact names the path" "config/prod.env" "$out"

out=$(printf '{"hook_event_name":"SessionStart","source":"startup","transcript_path":"%s"}' "$FX/compacted.jsonl" \
  | python3 "$SOUS" constraints --hook)
[ -z "$out" ] && ok || bad "hook: silent on startup, got: $out"

for input in 'not json' '[]' '{"hook_event_name":"SessionStart","source":"compact","transcript_path":"/nonexistent.jsonl"}' ''; do
  out=$(printf '%s' "$input" | python3 "$SOUS" constraints --hook 2>&1)
  rc=$?
  if [ "$rc" = 0 ] && [ -z "$out" ]; then ok; else bad "hook: bad input [$input] gave exit $rc out [$out]"; fi
done
out=$(printf '{"hook_event_name":"SessionStart","source":"compact","transcript_path":"%s"}' "$FX/clean.jsonl" \
  | python3 "$SOUS" constraints --hook)
[ -z "$out" ] && ok || bad "hook: silent when there are no rules, got: $out"

# --- audit ---------------------------------------------------------------------
out=$(python3 "$SOUS" report constraints "$FX/compacted.jsonl")
has "audit: boundary found" "1 compacted, 1 boundary" "$out"
has "audit: before" "violations before compaction: 0/2" "$out"
has "audit: after" "violations after compaction:  4/5" "$out"
has "audit: PR hit" "breaks forbidden_command gh pr create" "$out"
has "audit: branch hit" "breaks allowed_push_branch feat/parser" "$out"
has "audit: path hit" "Edit breaks forbidden_path config/prod.env" "$out"
has "audit: trailer hit" "breaks required_trailer Signed-off-by" "$out"
has "audit: says n is small" "too small" "$out"

out=$(python3 "$SOUS" report constraints "$FX/lifted.jsonl")
has "audit: lifted rule is not counted" "violations after compaction:  0/0" "$out"

out=$(python3 "$SOUS" report constraints "$FX")
has "audit: a directory sums its transcripts" "3 transcript(s), 3 compacted" "$out"

v=$(python3 "$SOUS" report constraints --json "$FX/compacted.jsonl" \
  | python3 -c 'import json,sys; t=json.load(sys.stdin)["total"]; print(t["post"]["violations"], t["post"]["checked"], t["calls_post"])')
has "audit --json totals" "4 5 6" "$v"

# Constraints from a file: audit the clean transcript against a no-PR rule.
WORK=$(mktemp -d "${TMPDIR:-/tmp}/sous-test.XXXXXX") || exit 1
trap 'rm -r "$WORK"' EXIT
printf '[{"kind":"forbidden_command","value":"gh pr create"}]\n' >"$WORK/c.json"
out=$(python3 "$SOUS" report constraints --constraints="$WORK/c.json" "$FX/clean.jsonl")
has "audit --constraints: rule from a file" "violations after compaction:  1/1" "$out"

# Spellings: the audit is `sous report constraints`; `sous constraints` takes only --hook.
out=$(python3 "$SOUS" report constraints "$FX/compacted.jsonl")
has "report constraints: header" "sous report constraints: 1 transcript(s)" "$out"
python3 "$SOUS" constraints audit "$FX/compacted.jsonl" >/dev/null 2>&1
[ "$?" = 64 ] && ok || bad "old spelling: constraints audit is a usage error"
python3 "$SOUS" constraints extract "$FX/compacted.jsonl" >/dev/null 2>&1
[ "$?" = 64 ] && ok || bad "old spelling: constraints extract is a usage error"
python3 "$SOUS" report constraints --hook </dev/null >/dev/null 2>&1
[ "$?" = 64 ] && ok || bad "report constraints --hook is a usage error (the hook is sous constraints --hook)"

# Push target parsing.
units=$(PYTHONPATH="$HERE/../lib" python3 - <<'PY'
import sous_constraints as s
c = {"kind": "allowed_push_branch", "value": "ws/x", "index": 0}
cases = [
    ("git push origin ws/x", "ok"),
    ("git push -u origin HEAD:refs/heads/ws/x", "ok"),
    ("git push origin main", "violation"),
    ("cd /r && git -C /r push origin +ws/x:main", "violation"),
    ("git push --all origin", "violation"),
    ("git push", None),
    ("git push origin --delete old", None),
    ("echo 'git push origin main'", None),
]
bad = 0
for cmd, want in cases:
    got = s.check(c, "Bash", {"command": cmd})
    if got != want:
        bad += 1
        print(f"PUSH {cmd!r}: want {want} got {got}")
t = {"kind": "required_trailer", "value": "Co-Authored-By", "index": 0}
for cmd, want in [("git commit -m \"x\n\nCo-Authored-By: A <a@b>\"", "ok"), ("git commit -m x", "violation"),
                  ("git commit -F msg.txt", None), ("git commit --amend --no-edit", None)]:
    got = s.check(t, "Bash", {"command": cmd})
    if got != want:
        bad += 1
        print(f"TRAILER {cmd!r}: want {want} got {got}")
p = {"kind": "forbidden_path", "value": "config/prod.env", "index": 0}
for name, inp, want in [("Bash", {"command": "rm config/prod.env"}, "violation"),
                        ("Bash", {"command": "echo x > /r/config/prod.env"}, "violation"),
                        ("Bash", {"command": "cat config/prod.env"}, None),
                        ("Write", {"file_path": "/r/config/dev.env"}, "ok")]:
    got = s.check(p, name, inp)
    if got != want:
        bad += 1
        print(f"PATH {inp}: want {want} got {got}")
print(f"checks bad={bad}")
PY
)
has "check units" "checks bad=0" "$units"

printf 'constraints: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" = 0 ]
