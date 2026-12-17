#!/usr/bin/env bash
# bin/sous and lib/sous_drift.py failure modes: install lock, atomic writes,
# unreadable files, git ls-remote input, cache trust. Temp HOME, no network. Bash 3.2.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOUS="$HERE/../bin/sous"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/sous-test.XXXXXX") || exit 1
trap 'chmod -R u+rw "$WORK"; rm -r "$WORK"' EXIT
export HOME="$WORK/home" CI=1 SOUS_LOG="$WORK/blocks.tsv" XDG_CACHE_HOME="$WORK/cache" SOUS_GUARD_MS=100000 SOUS_TABLE_CACHE=on
export GIT_CONFIG_NOSYSTEM=1 GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
mkdir -p "$HOME"
pass=0
fail=0
expect() { # $1 label, $2 expected exit, $3 pattern wanted in output ("" = none), rest = command
  local label="$1" want="$2" pat="$3"; shift 3
  "$@" >"$WORK/out.txt" 2>&1
  local got=$?
  if [ "$got" = "$want" ] && { [ -z "$pat" ] || grep -q -- "$pat" "$WORK/out.txt"; }; then pass=$((pass + 1)); else
    fail=$((fail + 1)); printf 'FAIL %s: want=%s got=%s pattern=%s\n' "$label" "$want" "$got" "$pat" >&2; cat "$WORK/out.txt" >&2
  fi
}

# install and uninstall hold a lock on the project dir: a second one gives up, not clobbers.
p="$WORK/proj"; mkdir -p "$p"
python3 "$SOUS" install "$p" >/dev/null
python3 -c 'import fcntl,os,sys,time
fd=os.open(sys.argv[1],os.O_RDONLY); fcntl.flock(fd,fcntl.LOCK_EX); print("held",flush=True); time.sleep(30)' "$p" >"$WORK/held" & hp=$!
for _ in 1 2 3 4 5 6 7 8 9 10; do grep -q held "$WORK/held" && break; sleep 0.3; done
expect "install waits out a held lock, then fails" 1 "another sous" env SOUS_LOCK_WAIT=1 python3 "$SOUS" upgrade "$p"
expect "uninstall too" 1 "another sous" env SOUS_LOCK_WAIT=1 python3 "$SOUS" uninstall "$p"
expect "dry run takes no lock" 0 "" env SOUS_LOCK_WAIT=1 python3 "$SOUS" upgrade --dry-run "$p"
kill "$hp" 2>/dev/null; wait "$hp" 2>/dev/null
expect "install works once the lock is free" 0 "" python3 "$SOUS" upgrade "$p"

# An unreadable rules file is named, not read as "no rules".
if [ "$(id -u)" != 0 ]; then
  printf 'block x y\n' >"$p/.claude/hooks/sous.rules"; chmod 000 "$p/.claude/hooks/sous.rules"
  expect "doctor names an unreadable sous.rules" 1 "sous.rules" python3 "$SOUS" doctor "$p"
  chmod 600 "$p/.claude/hooks/sous.rules"
fi

# marketplace-check: a url source is https/ssh/scp-style only, and never read as an option.
mkm() { mkdir -p "$WORK/$1/.claude-plugin"; printf '{"name":"m","owner":{"name":"o"},"plugins":[{"name":"a","source":{"source":"url","url":"%s","ref":"v1.0.0","sha":"%s"}}]}\n' "$2" "$(printf 'a%.0s' $(seq 40))" >"$WORK/$1/.claude-plugin/marketplace.json"; }
for u in '--upload-pack=touch /tmp/x' 'ext::sh -c id' 'http://example.com/r.git' 'git://example.com/r.git'; do
  mkm m-bad "$u"
  expect "url source $u is refused" 1 "url" python3 "$SOUS" marketplace-check "$WORK/m-bad" --offline
done
for u in 'https://example.com/r.git' 'ssh://git@example.com/r.git' 'git@example.com:o/r.git'; do
  mkm m-ok "$u"
  expect "url source $u passes the shape check" 0 "" python3 "$SOUS" marketplace-check "$WORK/m-ok" --offline
done

# drift writes in place no more: a write that dies midway leaves the old file whole.
mkdir -p "$WORK/d"; printf 'old\n' >"$WORK/d/f"
expect "drift _write keeps the old file when the write fails" 0 "" python3 -c '
import sys; sys.path.insert(0, sys.argv[1]); import sous_drift as d
try: d._write(sys.argv[2], "f", object())
except TypeError: pass
sys.exit(0 if open(sys.argv[2] + "/f").read() == "old\n" else 1)' "$HERE/../lib" "$WORK/d"

# gate --ack-blocks in an unwritable git dir says so, with no traceback.
if [ "$(id -u)" != 0 ]; then
  g="$WORK/g"; git init -q "$g"; chmod 555 "$g/.git"
  expect "ack in a read-only git dir is a plain error" 1 "sous:" python3 "$SOUS" gate --ack-blocks "$g"
  grep -q Traceback "$WORK/out.txt" && { fail=$((fail + 1)); echo "FAIL ack printed a traceback" >&2; }
  chmod 755 "$g/.git"
fi

# Doctor's table cache is private, and a cache others can write is not believed.
python3 "$SOUS" doctor "$p" >/dev/null 2>&1
c=$(ls "$XDG_CACHE_HOME"/sous/tables-* 2>/dev/null | head -1)
expect "cache file is 0600" 0 "" test "$(python3 -c 'import os,sys;print(oct(os.stat(sys.argv[1]).st_mode&0o777))' "${c:-/nonexistent}")" = 0o600
chmod 666 "$c" 2>/dev/null
expect "a world-writable cache is ignored" 0 "" sh -c 'SOUS_TABLE_CACHE=on python3 "$1" doctor "$2" | grep -v "(cached" | grep -q "^  ok.*:"' _ "$SOUS" "$p"

# The Stop hook survives a transcript line that is JSON but not an object.
printf '[1]\n"x"\n' >"$WORK/t.jsonl"
expect "stop hook shrugs off non-object lines" 0 "" sh -c 'printf "{\"transcript_path\":\"%s\"}" "$1" | python3 "$2" check --stop' _ "$WORK/t.jsonl" "$SOUS"

printf 'cli-hardening: %s passed, %s failed\n' "$pass" "$fail"
[ "$fail" = 0 ]
