#!/usr/bin/env bash
# `sous report drift` on synthetic git histories built here: each commit has a known
# answer (exec surface changed or not, version bumped in the commit, in the release,
# or not at all), so the counts are exact. Runs on bash 3.2 (no mapfile / declare -A).
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOUS="${SOUS_BIN:-$HERE/../cli/sous}"
FIX="$HERE/fixtures/plugin-drift"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/sous-test.XXXXXX") || exit 1
trap 'rm -rf "$WORK"' EXIT
pass=0
fail=0

ok() { pass=$((pass + 1)); }
bad() { fail=$((fail + 1)); printf 'FAIL %s\n' "$1" >&2; }

# commit DAY MESSAGE: stage all, commit at a fixed date (day N of 2026-01)
commit() {
  git add -A >/dev/null
  GIT_AUTHOR_DATE="2026-01-$1T12:00:00Z" GIT_COMMITTER_DATE="2026-01-$1T12:00:00Z" \
    git -c user.name=fixture -c user.email=fixture@example.invalid -c commit.gpgsign=false \
    commit -q -m "$2" >/dev/null
}
manifest() {  # manifest DIR NAME VERSION
  mkdir -p "$1/.claude-plugin"
  printf '{"name": "%s", "version": "%s"}\n' "$2" "$3" >"$1/.claude-plugin/plugin.json"
}

# --- repo A: a marketplace with two plugins, versions in plugin.json
A="$WORK/market"
mkdir -p "$A/.claude-plugin" && cd "$A" && git init -q .
cp "$FIX/marketplace.json" .claude-plugin/marketplace.json
manifest plugins/alpha alpha 1.0.0
mkdir -p plugins/alpha/hooks plugins/alpha/scripts plugins/beta/commands
cp "$FIX/hooks.json" plugins/alpha/hooks/hooks.json
printf 'echo guard\n' >plugins/alpha/scripts/guard.sh
printf 'alpha\n' >plugins/alpha/README.md
manifest plugins/beta beta 0.1.0
cp "$FIX/run.md" plugins/beta/commands/run.md
commit 01 "c1 create: not an update"
printf 'alpha, more\n' >plugins/alpha/README.md;           commit 02 "c2 readme: update, not exec"
printf 'echo guard v2\n' >plugins/alpha/scripts/guard.sh;  commit 03 "c3 hook-named script: exec, no bump here"
manifest plugins/alpha alpha 1.0.1;                        commit 05 "c4 bump only: closes c3's release 2 days on"
cp "$FIX/hooks-v2.json" plugins/alpha/hooks/hooks.json
manifest plugins/alpha alpha 1.0.2;                        commit 06 "c5 hooks + bump in one commit"
cp "$FIX/run-prose.md" plugins/beta/commands/run.md;       commit 07 "c6 command prose only: not exec"
cp "$FIX/run-shell.md" plugins/beta/commands/run.md;       commit 08 "c7 command shell line: exec, never bumped"
cp "$FIX/mcp.json" plugins/beta/.mcp.json;                 commit 09 "c8 MCP server: exec, never bumped"
git mv plugins/beta/commands/run.md plugins/beta/commands/tree.md
commit 09 "c8b command moved, same text: update, not exec"
mkdir -p plugins/alpha/bin && printf '#!/bin/sh\n' >plugins/alpha/bin/tool
commit 10 "c9 bin/: exec, open release"
printf 'notes\n' >NOTES.md;                                commit 11 "c10 outside any plugin: ignored"
manifest vendor/copy copy 1.0.0;                           commit 12 "c11 unlisted plugin.json dir"
mkdir -p vendor/copy/hooks && printf 'x\n' >vendor/copy/hooks/run.sh
commit 13 "c12 hook in a plugin the marketplace never lists: ignored"

# --- repo B: a fork of A (same first commit), counted once
git clone -q "$A" "$WORK/fork" 2>/dev/null

# --- repo C: one plugin at the repo root, version only in the marketplace entry
C="$WORK/single"
mkdir -p "$C/.claude-plugin" "$C/hooks" && cd "$C" && git init -q .
printf '{"name": "solo"}\n' >.claude-plugin/plugin.json
printf '{"name":"m","owner":{"name":"o"},"plugins":[{"name":"solo","source":"./","version":"1.0.0"}]}\n' \
  >.claude-plugin/marketplace.json
cp "$FIX/hooks.json" hooks/hooks.json
commit 01 "create"
cp "$FIX/hooks-v2.json" hooks/hooks.json;                  commit 02 "hooks: exec"
printf '{"name":"m","owner":{"name":"o"},"plugins":[{"name":"solo","source":"./","version":"1.1.0"}]}\n' \
  >.claude-plugin/marketplace.json;                        commit 02 "marketplace bump: closes the release"
printf '{"name": "solo", "mcpServers": {"x": {"command": "x"}}}\n' >.claude-plugin/plugin.json
commit 03 "inline mcpServers in plugin.json: manifest exec, open"
printf 'docs\n' >hooks/README.md;                         commit 04 "doc under hooks/: update, not exec"
cp "$FIX/mcp.json" .mcp.json;                              commit 05 "MCP server added: exec, open"
sed 's/"command"/"description": "a label", "command"/' "$FIX/mcp.json" >.mcp.json
commit 06 "MCP label only: update, not exec"

# --- repo D: version in plugin.json AND in the marketplace entry. The client keys on
# plugin.json, so a bump in the marketplace entry alone is not a bump.
D="$WORK/pinned"
mkdir -p "$D/.claude-plugin" "$D/hooks" && cd "$D" && git init -q .
mkt_d() { printf '{"name":"m","owner":{"name":"o"},"plugins":[{"name":"pin","source":"./","version":"%s"}]}\n' "$1" \
  >.claude-plugin/marketplace.json; }
manifest . pin 1.0.0; mkt_d 1.0.0
cp "$FIX/hooks.json" hooks/hooks.json;                     commit 01 "create"
cp "$FIX/hooks-v2.json" hooks/hooks.json;                  commit 02 "hooks: exec"
mkt_d 1.1.0;                                               commit 02 "marketplace-only bump: NOT a bump"
cp "$FIX/hooks.json" hooks/hooks.json;                     commit 03 "hooks back: exec"
manifest . pin 1.0.1;                                      commit 05 "plugin.json bump: closes both, 3 and 2 days on"
cp "$FIX/hooks-v2.json" hooks/hooks.json;                  commit 06 "hooks: exec"
mkt_d 1.2.0;                                               commit 06 "marketplace-only bump: release stays open"
printf '{"name": "pin", "version": "1.0.1", "mcpServers": {"x": {"command": "x"}}}\n' >.claude-plugin/plugin.json
printf '{"name":"m","owner":{"name":"o"},"plugins":[{"name":"pin","source":"./","version":"1.2.0","mcpServers":{"x":{"command":"x"}}}]}\n' \
  >.claude-plugin/marketplace.json;                        commit 07 "same MCP server in plugin.json and entry: one exec change"
printf '{"name": "pin", "version": "1.0.2", "mcpServers": {"x": {"command": "x"}}}\n' >.claude-plugin/plugin.json
commit 08 "plugin.json bump: closes the open release"
printf '{"name":"m","owner":{"name":"o"},"plugins":[{"name":"pin","source":"./","version":"1.2.0"}]}\n' \
  >.claude-plugin/marketplace.json;                        commit 09 "copy dropped from the entry: same server, not exec"

# --- repo E: no version anywhere. The client keys it by commit and delivers every change.
E="$WORK/nover"
mkdir -p "$E/.claude-plugin" "$E/hooks" && cd "$E" && git init -q .
printf '{"name": "free"}\n' >.claude-plugin/plugin.json
printf '{"name":"m","owner":{"name":"o"},"plugins":[{"name":"free","source":"./"}]}\n' >.claude-plugin/marketplace.json
cp "$FIX/hooks.json" hooks/hooks.json;                     commit 01 "create"
cp "$FIX/hooks-v2.json" hooks/hooks.json;                  commit 02 "hooks: exec, tracks HEAD"
cp "$FIX/hooks.json" hooks/hooks.json;                     commit 03 "hooks: exec, tracks HEAD"
cd "$WORK" || exit 1

# field FILE EXPR: evaluate a Python expression over the JSON in FILE (bound to d)
field() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$1" "$2"; }
expect() {  # expect LABEL WANT GOT
  if [ "$2" = "$3" ]; then ok; else bad "$1: want $2, got $3"; fi
}

python3 "$SOUS" report drift --json "$A" >"$WORK/a.json"; rc=$?
expect "repo A exit" 0 "$rc"
expect "A plugins" 2 "$(field "$WORK/a.json" 'd["total"]["plugins"]')"
expect "A updates (content commits, creation and bump-only excluded)" 8 "$(field "$WORK/a.json" 'd["total"]["updates"]')"
expect "A exec updates" 5 "$(field "$WORK/a.json" 'd["total"]["exec"]')"
expect "A no bump in release" 3 "$(field "$WORK/a.json" 'd["total"]["vexec_unbumped"]')"
expect "A no bump in same commit" 4 "$(field "$WORK/a.json" 'd["total"]["vexec_unbumped_commit"]')"
expect "A no bump within 24h" 4 "$(field "$WORK/a.json" 'd["total"]["vexec_unbumped_1d"]')"
expect "A plugins that shipped one" "2 2" "$(field "$WORK/a.json" 'd["total"]["plugins_vexec"], d["total"]["plugins_vexec_unbumped"]' | tr -d '(),')"
expect "A kinds" "1 1 1 1 1 0" "$(field "$WORK/a.json" '" ".join(str(d["total"]["kinds"][k]) for k in ("hooks","bin","mcp","script","shell","manifest"))')"
expect "A headline share" "0.6" "$(field "$WORK/a.json" 'd["headline"]["share"]')"
expect "A headline dates" "2026-01-02 2026-01-10" "$(field "$WORK/a.json" 'd["headline"]["updates_from"] + " " + d["headline"]["updates_to"]')"

python3 "$SOUS" report drift --json "$A" "$WORK/fork" "$C" >"$WORK/all.json"
expect "fork counted once" 2 "$(field "$WORK/all.json" 'len(d["repos"])')"
expect "fork named in errors" "True" "$(field "$WORK/all.json" '"fork or mirror" in d["errors"][0]["error"]')"
expect "C: exec hooks + manifest + mcp" "3 2" "$(field "$WORK/all.json" 'd["repos"][1]["summary"]["vexec"], d["repos"][1]["summary"]["vexec_unbumped"]' | tr -d '(),')"
expect "C: plugin.json has no version, so the marketplace bump closes the release" "1" "$(field "$WORK/all.json" 'd["repos"][1]["summary"]["vexec_unbumped_commit"] - d["repos"][1]["summary"]["vexec_unbumped"]')"
expect "C: updates (doc and label edits count, as non-exec)" "5" "$(field "$WORK/all.json" 'd["repos"][1]["summary"]["updates"]')"
expect "C: kinds" "1 1 1" "$(field "$WORK/all.json" '" ".join(str(d["repos"][1]["summary"]["kinds"][k]) for k in ("hooks","manifest","mcp"))')"
expect "C: root plugin name" "solo" "$(field "$WORK/all.json" 'd["repos"][1]["plugins"][0]["name"]')"

python3 "$SOUS" report drift --json "$D" >"$WORK/d.json"
# sumf FILE KEY...: the first repo's summary values, space separated
sumf() { f=$1; shift; python3 -c 'import json,sys; s=json.load(open(sys.argv[1]))["repos"][0]["summary"]; print(" ".join(str(s[k]) for k in sys.argv[2:]))' "$f" "$@"; }
expect "D: versioned exec updates (a duplicated declaration counts once)" 4 "$(sumf "$WORK/d.json" vexec)"
expect "D: marketplace-only bump does not close a release" 0 "$(sumf "$WORK/d.json" vexec_unbumped)"
expect "D: no bump in the same commit" 4 "$(sumf "$WORK/d.json" vexec_unbumped_commit)"
expect "D: marketplace-only bump does not stop the 24h clock" 3 "$(sumf "$WORK/d.json" vexec_unbumped_1d)"
expect "D: release lags in days (marketplace-only bumps close nothing)" "3 2 2 1" "$(field "$WORK/d.json" '" ".join(str(u["lag"] // 86400) for u in d["repos"][0]["plugins"][0]["exec"])')"
expect "D: no unversioned changes" 0 "$(sumf "$WORK/d.json" uexec)"

python3 "$SOUS" report drift --json "$E" >"$WORK/e.json"
expect "E: unversioned exec changes are their own class" "2 1" "$(sumf "$WORK/e.json" uexec plugins_uexec)"
expect "E: not in the no-bump numerator or denominator" "0 0" "$(sumf "$WORK/e.json" vexec vexec_unbumped)"
expect "E: no release with a versioned exec change" 0 "$(sumf "$WORK/e.json" releases_exec)"
expect "E: headline counts it" 2 "$(field "$WORK/e.json" 'd["headline"]["unversioned_exec_updates"]')"
out=$(python3 "$SOUS" report drift "$E")
case "$out" in *"tracks HEAD; gets every change"*"2 exec changes in 1 plugins"*) ok ;; *) bad "text unversioned line: $out" ;; esac

python3 "$SOUS" report drift --csv "$A" "$C" >"$WORK/out.csv"
expect "csv rows (header, 2 repos, TOTAL)" 4 "$(wc -l <"$WORK/out.csv" | tr -d ' ')"
expect "csv total row" "TOTAL" "$(tail -1 "$WORK/out.csv" | cut -d, -f1)"

out=$(python3 "$SOUS" report drift "$A")
case "$out" in *"3 of 5 = 60.0% (95% CI 23.1-88.2%)"*) ok ;; *) bad "text headline: $out" ;; esac

python3 "$SOUS" report drift >/dev/null 2>&1; expect "no directory: usage" 64 "$?"
python3 "$SOUS" report drift --bogus "$A" >/dev/null 2>&1; expect "unknown flag: usage" 64 "$?"
python3 "$SOUS" report drift "$WORK/none" >/dev/null 2>&1; expect "missing directory only: exit 1" 1 "$?"
mkdir "$WORK/notgit"
python3 "$SOUS" report drift "$WORK/notgit" "$A" >"$WORK/mixed.txt" 2>&1; rc=$?
expect "a non-repo is skipped, the rest counted" 0 "$rc"
grep -q "skip  $WORK/notgit" "$WORK/mixed.txt" && ok || bad "non-repo skip line"

PYTHONPATH="$HERE/../lib" python3 -c '
import sous_plugin_drift as m
lo, hi = m.wilson(5, 10)
assert (round(lo, 4), round(hi, 4)) == (0.2366, 0.7634), (lo, hi)
assert m.wilson(0, 0) == (0.0, 0.0)
assert m._public_url("https://u:p@github.com/a/b.git") == "https://github.com/a/b.git"
loc, ext = m.marketplace_entries({"metadata": {"pluginRoot": "./plugins"}, "plugins": [
    {"name": "a", "source": "a"}, {"name": "b", "source": "./x/b"}, {"name": "c", "source": {"source": "github"}},
    {"name": "d", "source": "../../out"}]})
assert sorted(loc) == ["plugins/a", "x/b"] and ext == 1, (loc, ext)
' && ok || bad "pure functions: wilson, url, marketplace entries"

python3 "$SOUS" plugin-drift "$A" >/dev/null 2>&1; expect "old spelling plugin-drift: unknown command" 64 "$?"
out=$(python3 "$SOUS" report drift "$A")
case $out in "sous report drift: 1 repo(s)"*) ok ;; *) bad "report drift: header, got: $(printf '%s' "$out" | head -1)" ;; esac

echo "plugin-drift: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
