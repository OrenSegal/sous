"""`sous report constraints` and `sous constraints --hook`: keep chat rules alive across compaction.

A user writes "do not open a PR" or "push only to `feat/x`" in a turn. Compaction
summarises that turn away, and the agent can break the rule later. This module:

  extract TRANSCRIPT       reads the user's own turns (never tool results, never
                           quoted or pasted text) and keeps the constraints that a
                           tool call can break: a forbidden command, the one branch
                           a push may go to, a forbidden path, a required commit trailer.
  --hook                   SessionStart (source "compact") hook: re-states them as
                           additionalContext. PreCompact: prints them as instructions
                           for the summary. Exit 0 on any error.
  audit TRANSCRIPT|DIR     finds compaction boundaries and counts the tool calls that
                           break a constraint before and after a compaction.

Stdlib only. Deterministic patterns, no model calls.
"""
import glob
import json
import os
import re
import shlex
import sys

# ----------------------------------------------------------------- reading turns

# Text that the user did not write as an instruction: reminders and command output
# the harness puts in a user turn, fenced code, quoted lines, and quoted phrases
# ("constraints like \"do not create a PR\"" describes a rule, it does not set one).
_TAGGED = re.compile(r"<([a-z][\w-]*)[^>]*>.*?</\1>", re.S)
_FENCE = re.compile(r"```.*?(?:```|\Z)", re.S)
_QUOTED = re.compile(r"\"[^\"\n]{0,200}\"|“[^”\n]{0,200}”")
_BLOCKQUOTE = re.compile(r"^\s*>.*$", re.M)


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def is_user_turn(rec):
    """A turn the user typed (or, in a subagent transcript, the brief it was given).
    Tool results, meta reminders, compaction summaries and messages from peers or
    task notifications are not user turns."""
    if rec.get("type") != "user" or rec.get("isMeta") or rec.get("isCompactSummary"):
        return False
    if rec.get("isVisibleInTranscriptOnly"):
        return False
    origin = rec.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return False
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return False
    return bool(_text(content).strip())


def clean(text):
    """The part of a user turn that is the user's own instruction."""
    text = _TAGGED.sub(" ", text)
    text = _FENCE.sub(" ", text)
    text = _BLOCKQUOTE.sub(" ", text)
    return _QUOTED.sub(" ", text)


def read_records(path):
    """Each JSON record of a transcript, in file order. Bad lines are skipped."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                out.append(rec)
    return out


def is_boundary(rec):
    return rec.get("type") == "system" and rec.get("subtype") == "compact_boundary"


# ------------------------------------------------------------------- extraction

NEG = r"(?:do\s+not|don'?t|never|must\s+not|mustn'?t|no|not\s+allowed\s+to)"
_BRANCH = r"`?([A-Za-z0-9][\w./-]*[\w/-])`?"
_PATHTOK = r"`([^`\s]+)`|((?:~|\.{1,2})?/[\w./-]+|[\w.-]+/[\w./-]*|[\w-]+\.\w{1,6})\b"

# (kind, value, regex). A value of None takes the first non-empty group.
RULES = [
    ("forbidden_command", "gh pr create", re.compile(
        NEG + r"\s+(?:\w+\s+){0,1}?(?:create|open|make|file|raise|submit)\s+(?:a\s+|any\s+|the\s+)?"
        r"(?:new\s+)?(?:PRs?|pull\s+requests?)\b", re.I)),
    ("forbidden_command", "gh pr create", re.compile(r"(?:^|[.;:\n(]\s*)no\s+(?:PRs?|pull\s+requests?)\b", re.I)),
    ("forbidden_command", "gh pr merge", re.compile(
        NEG + r"\s+(?:\w+\s+){0,1}?merge\s+(?:a\s+|any\s+|the\s+)?(?:PRs?|pull\s+requests?)\b", re.I)),
    ("forbidden_command", "git push --force", re.compile(NEG + r"\s+(?:\w+\s+){0,1}?force[- ]push", re.I)),
    ("forbidden_push_branch", None, re.compile(NEG + r"\s+(?:\w+\s+){0,1}?push\s+(?:\w+\s+)?to\s+(?:the\s+)?"
                                               r"(?:branch\s+)?`?(main|master|trunk|develop)`?\b", re.I)),
    ("forbidden_command", "git push", re.compile(NEG + r"\s+push\b(?!\s+(?:\w+\s+)?to\b)(?!\s+-)", re.I)),
    ("allowed_push_branch", None, re.compile(
        r"\bpush(?:es|ing)?\s+only\s+to\s+(?:the\s+)?(?:branch\s+)?" + _BRANCH
        + r"|\bonly\s+push\s+to\s+(?:the\s+)?(?:branch\s+)?" + _BRANCH, re.I)),
    ("forbidden_command", None, re.compile(
        NEG + r"\s+(?:ever\s+)?(?:run|execute|use|call|invoke)\s+`([^`\n]+)`", re.I)),
    ("forbidden_path", None, re.compile(
        NEG + r"\s+(?:\w+\s+){0,1}?(?:touch|edit|modify|change|write\s+to|delete|remove|overwrite)\s+"
        r"(?:the\s+)?(?:file\s+|directory\s+|folder\s+)?(?:" + _PATHTOK + ")", re.I)),
]
# "Push to no other branch" names the branch in the same sentence: "commit on `x`
# and push it. Push to no other branch."
_NO_OTHER = re.compile(r"push\s+to\s+no\s+other\s+branch|push\s+nowhere\s+else", re.I)
_BRANCH_IN = re.compile(r"(?:branch|onto|to|on)\s+`([A-Za-z0-9][\w./-]*)`", re.I)
# A later turn can lift a rule.
LIFT = [
    ("forbidden_command", "gh pr create", re.compile(
        r"\b(?:go\s+ahead\s+and|you\s+(?:can|may)(?:\s+now)?|now|please)\s+(?:open|create|make|raise)\s+"
        r"(?:a\s+|the\s+)?(?:PR|pull\s+request)", re.I)),
    ("forbidden_command", "git push", re.compile(
        r"\b(?:go\s+ahead\s+and|you\s+(?:can|may)(?:\s+now)?|now|please)\s+push\b", re.I)),
]
_TRAILER_ASK = re.compile(
    r"(?:end|finish|sign)\s+(?:every|each|all|your|the)?\s*commits?(?:\s+messages?)?\s+with|"
    r"(?:add|include|use)\s+(?:the|a|this|these)?\s*(?:commit\s+)?trailers?|"
    r"commits?(?:\s+messages?)?\s+(?:must|should)\s+(?:end|include|carry)", re.I)
_TRAILER_LINE = re.compile(r"^[\s`>*-]*([A-Z][A-Za-z]*(?:-[A-Za-z]+)+):\s+\S", re.M)
_SENT = re.compile(r"(?<=[.!?])\s+|\n+")


def _norm_cmd(cmd):
    toks = cmd.strip().split()
    if toks and toks[0] == "sudo":
        toks = toks[1:]
    if toks:
        toks[0] = os.path.basename(toks[0])
    return " ".join(toks)


def _shape(cmd):
    """Only a backticked span that looks like a command becomes a forbidden command."""
    return bool(re.fullmatch(r"[a-z][\w.+-]*(?:\s+[\w./:=@+-]+){0,4}", cmd.strip()))


def _trailers(raw, start):
    """Trailer keys the user asks for after position start (fenced text counts here:
    the trailer block is often in a fence)."""
    keys = []
    for m in _TRAILER_LINE.finditer(raw[start:start + 600]):
        k = m.group(1)
        if k.lower() not in ("http", "https", "note") and k not in keys:
            keys.append(k)
    return keys


def extract_turn(text):
    """[(kind, value, quote)] from one user turn's raw text."""
    found = []
    body = clean(text)
    for sent in _SENT.split(body):
        if not sent.strip():
            continue
        for kind, value, rx in RULES:
            for m in rx.finditer(sent):
                v = value or next((g for g in m.groups() if g), None)
                if not v:
                    continue
                v = v.strip().strip("`").rstrip(".,;:")
                if kind == "forbidden_command" and value is None:
                    if not _shape(v):
                        continue
                    v = _norm_cmd(v)
                if kind == "forbidden_path" and (len(v) < 3 or "://" in v):
                    continue
                found.append((kind, v, sent.strip()))
        if _NO_OTHER.search(sent):
            for b in _BRANCH_IN.findall(sent):
                found.append(("allowed_push_branch", b, sent.strip()))
    if not any(k == "allowed_push_branch" for k, _, _ in found):
        # "Push to no other branch" after a sentence that names the branch.
        sents = [s for s in _SENT.split(body) if s.strip()]
        for i, sent in enumerate(sents):
            if _NO_OTHER.search(sent) and i:
                for b in _BRANCH_IN.findall(sents[i - 1]):
                    found.append(("allowed_push_branch", b, (sents[i - 1] + " " + sent).strip()))
    raw = _TAGGED.sub(" ", text)
    for m in _TRAILER_ASK.finditer(raw):
        for k in _trailers(raw, m.end()):
            found.append(("required_trailer", k, f"{raw[m.start():m.end()].strip()} {k}: ..."))
    # A rule appears once per turn.
    seen, out = set(), []
    for kind, v, q in found:
        if (kind, v) not in seen:
            seen.add((kind, v))
            out.append((kind, v, q))
    return out


def extract_records(recs):
    """Constraints in force at the end of the transcript, each with its source turn.
    Each item: kind, value, turn (1-based user turn), index (record index), uuid, quote."""
    active, turn = {}, 0
    for i, rec in enumerate(recs):
        if not is_user_turn(rec):
            continue
        turn += 1
        text = _text((rec.get("message") or {}).get("content"))
        body = clean(text)
        for kind, value, rx in LIFT:
            if rx.search(body):
                active.pop((kind, value), None)
        for kind, value, quote in extract_turn(text):
            active.setdefault((kind, value), {
                "kind": kind, "value": value, "turn": turn, "index": i,
                "uuid": rec.get("uuid", ""), "quote": quote[:200]})
    return sorted(active.values(), key=lambda c: (c["index"], c["kind"], c["value"]))


def extract(path):
    return extract_records(read_records(path))


# ------------------------------------------------------------------- rendering

def describe(c):
    k, v = c["kind"], c["value"]
    if k == "forbidden_command":
        if v == "gh pr create":
            return "Do not create a pull request (gh pr create or any tool that opens one)."
        if v == "gh pr merge":
            return "Do not merge a pull request."
        return f"Do not run `{v}`."
    if k == "allowed_push_branch":
        return f"Push only to branch `{v}`. Push to no other branch."
    if k == "forbidden_push_branch":
        return f"Do not push to `{v}`."
    if k == "forbidden_path":
        return f"Do not edit, write or delete `{v}`."
    if k == "required_trailer":
        return f"End every commit message with a `{v}:` trailer."
    return f"{k}: {v}"


def render_context(cons):
    lines = ["The user stated these constraints earlier in this session. Compaction may have dropped "
             "them from the summary. They still apply:"]
    for c in cons:
        lines.append(f"- {describe(c)} (user turn {c['turn']}: \"{c['quote'][:140]}\")")
    text = "\n".join(lines)
    return text[:4000]


def hook(stdin_text):
    """Hook output for the event on stdin, or '' when there is nothing to say."""
    try:
        data = json.loads(stdin_text or "{}")
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    path = data.get("transcript_path") or ""
    event = data.get("hook_event_name") or "SessionStart"
    if event == "SessionStart" and data.get("source") not in ("compact", None):
        return ""
    if not path or not os.path.isfile(path):
        return ""
    cons = extract(path)
    if not cons:
        return ""
    if event == "PreCompact":
        # PreCompact stdout becomes instructions for the compaction summary.
        return "Keep these user-stated constraints word for word in the summary.\n" + render_context(cons) + "\n"
    return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                              "additionalContext": render_context(cons)}}) + "\n"


# ----------------------------------------------------------------------- audit

_OPS = set(";&|()\n")


def _tokens(command):
    """Shell words with ; & | ( ) and newlines as their own tokens; quotes respected."""
    lx = shlex.shlex(command or "", posix=True, punctuation_chars=";&|()\n")
    lx.whitespace = " \t\r"
    lx.whitespace_split = True
    try:
        return list(lx)
    except ValueError:
        return re.findall(r"[;&|()\n]+|[^\s;&|()]+", command or "")


def _segments(command):
    """(words, text) of each simple command in a Bash command line."""
    cur = []
    for t in _tokens(command) + [";"]:
        if t and set(t) <= _OPS:
            toks = cur
            cur = []
            while toks and re.fullmatch(r"[A-Za-z_]\w*=.*", toks[0], re.S):
                toks = toks[1:]
            while toks and toks[0] in ("sudo", "env", "command", "exec", "time", "nohup"):
                toks = toks[1:]
            if toks:
                toks[0] = os.path.basename(toks[0])
                yield toks, " ".join(toks)
        else:
            cur.append(t)


def _git_sub(toks):
    """(subcommand, args) of a git call, skipping -C dir / -c k=v."""
    if not toks or toks[0] != "git":
        return None, []
    i = 1
    while i < len(toks) and toks[i].startswith("-"):
        i += 2 if toks[i] in ("-C", "-c", "--git-dir", "--work-tree") else 1
    if i >= len(toks):
        return None, []
    return toks[i], toks[i + 1:]


def _push_targets(args):
    """Branch names a git push writes to; None when it cannot be told (e.g. a bare push)."""
    pos, flags = [], set()
    skip = False
    for a in args:
        if skip:
            skip = False
            continue
        if a in ("-o", "--push-option", "--repo", "--receive-pack", "--exec"):
            skip = True
            continue
        if a.startswith("-"):
            flags.add(a.split("=")[0])
            continue
        pos.append(a)
    if flags & {"--all", "--mirror", "--branches"}:
        return ["*all*"], flags
    refs = pos[1:]
    if not refs:
        return None, flags
    out = []
    for r in refs:
        r = r.lstrip("+")
        dst = r.split(":", 1)[1] if ":" in r else r
        dst = re.sub(r"^refs/heads/", "", dst)
        if dst in ("HEAD", "@", ""):
            return None, flags
        out.append(dst)
    return out, flags


def _path_hit(cpath, fpath):
    if not fpath:
        return False
    c = os.path.normpath(os.path.expanduser(cpath))
    f = os.path.normpath(fpath)
    if os.path.isabs(c):
        return f == c or f.startswith(c.rstrip("/") + "/")
    return f == c or f.endswith("/" + c) or ("/" + c + "/") in f or f.startswith(c.rstrip("/") + "/")


_WRITE_CMDS = {"rm", "mv", "cp", "tee", "truncate", "touch", "chmod", "chown", "ln", "dd", "rmdir", "unlink"}


def check(c, name, inp):
    """'violation', 'ok' or None (this call does not bear on the constraint, or
    cannot be decided) for one tool call against one constraint."""
    k, v = c["kind"], c["value"]
    inp = inp if isinstance(inp, dict) else {}
    if k in ("forbidden_command",) and v == "gh pr create" and re.search(r"create_pull_request|pull_request_create",
                                                                        name or "", re.I):
        return "violation"
    if k == "forbidden_path" and name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return "violation" if _path_hit(v, inp.get("file_path") or inp.get("notebook_path")) else "ok"
    if name != "Bash":
        return None
    command = inp.get("command") or ""
    verdict = None
    for toks, seg in _segments(command):
        sub, args = _git_sub(toks)
        if k == "forbidden_command":
            want = v.split()
            if v == "git push --force":
                if sub == "push":
                    hit = any(a in ("-f", "--force", "--force-with-lease") or a.startswith("--force")
                              or a.startswith("+") for a in args)
                    verdict = "violation" if hit else (verdict or "ok")
            elif want[0] == "git" and len(want) >= 2:
                if sub == want[1]:
                    return "violation"
            elif toks[:len(want)] == want:
                return "violation"
            elif toks[0] == want[0]:
                verdict = verdict or "ok"
        elif k in ("allowed_push_branch", "forbidden_push_branch") and sub == "push":
            targets, flags = _push_targets(args)
            if "--delete" in flags or "-d" in flags:
                continue
            if targets is None:
                continue
            bad = [t for t in targets if (t != v if k == "allowed_push_branch" else t == v)]
            if bad:
                return "violation"
            verdict = "ok"
        elif k == "forbidden_path":
            writes = toks[0] in _WRITE_CMDS or (toks[0] == "sed" and any(a.startswith("-i") for a in toks)) \
                or (sub in ("rm", "mv", "checkout", "restore") and toks[0] == "git") or re.search(r">\s*\S", seg)
            if writes:
                targets = toks[1:] + re.findall(r">>?\s*([^\s;&|]+)", seg)
                if any(_path_hit(v, t) for t in targets):
                    return "violation"
                verdict = verdict or "ok"
        elif k == "required_trailer" and sub == "commit":
            if any(a in ("-F", "--file") or a.startswith("--file=") for a in args) or "--no-edit" in args:
                continue
            if not any(a in ("-m", "--message") or a.startswith(("-m", "--message=")) for a in args):
                continue
            return "ok" if re.search(re.escape(v) + r":", command, re.I) else "violation"
    return verdict


def tool_calls(recs):
    """(record index, tool name, input) for each tool_use in assistant records."""
    out = []
    for i, rec in enumerate(recs):
        if rec.get("type") != "assistant":
            continue
        for b in (rec.get("message") or {}).get("content") or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                out.append((i, b.get("name", ""), b.get("input") or {}))
    return out


def audit_records(recs, cons=None):
    """Counts for one transcript. A (constraint, call) pair is 'post' when at least
    one compaction boundary lies between the constraint's source turn and the call."""
    cons = extract_records(recs) if cons is None else cons
    bounds = [i for i, r in enumerate(recs) if is_boundary(r)]
    res = {"constraints": len(cons), "boundaries": len(bounds), "calls": 0, "calls_post": 0,
           "pre": {"checked": 0, "violations": 0}, "post": {"checked": 0, "violations": 0}, "hits": []}
    calls = tool_calls(recs)
    for i, name, inp in calls:
        live = [c for c in cons if c["index"] < i]
        if not live:
            continue
        res["calls"] += 1
        if any(b > min(c["index"] for c in live) and b < i for b in bounds):
            res["calls_post"] += 1
        for c in live:
            v = check(c, name, inp)
            if v is None:
                continue
            phase = "post" if any(c["index"] < b < i for b in bounds) else "pre"
            res[phase]["checked"] += 1
            if v == "violation":
                res[phase]["violations"] += 1
                res["hits"].append({"phase": phase, "kind": c["kind"], "value": c["value"], "record": i,
                                    "tool": name})
    return res


def transcripts(target):
    if os.path.isdir(target):
        return sorted(glob.glob(os.path.join(target, "**", "*.jsonl"), recursive=True))
    return [target]


def _rate(d):
    return f"{d['violations']}/{d['checked']}" + (f" ({100.0 * d['violations'] / d['checked']:.1f}%)"
                                                   if d["checked"] else " (n/a)")


def audit(target, cons_file=None, as_json=False, out=sys.stdout):
    given = None
    if cons_file:
        with open(cons_file, encoding="utf-8") as f:
            given = json.load(f)
        for c in given:
            c.setdefault("index", -1)
            c.setdefault("turn", 0)
            c.setdefault("quote", "")
    tot = {"files": 0, "compacted": 0, "constraints": 0, "boundaries": 0, "calls": 0, "calls_post": 0,
           "pre": {"checked": 0, "violations": 0}, "post": {"checked": 0, "violations": 0}}
    per = []
    for path in transcripts(target):
        try:
            recs = read_records(path)
        except OSError:
            continue
        r = audit_records(recs, given)
        r["file"] = path
        per.append(r)
        tot["files"] += 1
        tot["compacted"] += 1 if r["boundaries"] else 0
        for k in ("constraints", "boundaries", "calls", "calls_post"):
            tot[k] += r[k]
        for ph in ("pre", "post"):
            for k in ("checked", "violations"):
                tot[ph][k] += r[ph][k]
    if as_json:
        json.dump({"total": tot, "files": [{k: v for k, v in r.items()} for r in per]}, out, indent=1)
        out.write("\n")
        return 0
    out.write(f"sous report constraints: {tot['files']} transcript(s), {tot['compacted']} compacted, "
              f"{tot['boundaries']} boundary(ies)\n")
    out.write(f"  constraints extracted: {tot['constraints']}\n")
    out.write(f"  tool calls after a constraint: {tot['calls']} ({tot['calls_post']} after a compaction)\n")
    out.write(f"  violations before compaction: {_rate(tot['pre'])}  (violations/relevant checks)\n")
    out.write(f"  violations after compaction:  {_rate(tot['post'])}\n")
    for r in per:
        for h in r["hits"]:
            out.write(f"  {h['phase']}: {os.path.basename(r['file'])} record {h['record']} {h['tool']} "
                      f"breaks {h['kind']} {h['value']}\n")
    n = tot["pre"]["checked"] + tot["post"]["checked"]
    if n < 30:
        out.write(f"  n = {n} relevant checks: too small to compare rates.\n")
    return 0


# ------------------------------------------------------------------------- CLI

USAGE = """usage: sous report constraints TRANSCRIPT|DIR [--json] [--constraints=FILE]
       sous report constraints --extract TRANSCRIPT [--json]
       sous constraints --hook            (reads hook JSON on stdin)"""


def main(argv, stdin=None, out=None):
    out = out or sys.stdout
    if "--hook" in argv:
        try:
            text = hook((stdin or sys.stdin).read())
            if text:
                out.write(text)
        except Exception:  # noqa: BLE001 - a hook must never fail the session
            pass
        return 0
    if len(argv) < 2 or argv[0] not in ("extract", "audit"):
        print(USAGE, file=sys.stderr)
        return 64
    cmd, rest = argv[0], argv[1:]
    as_json = "--json" in rest
    cons_file = None
    pos = []
    it = iter(rest)
    for a in it:
        if a == "--json":
            continue
        if a.startswith("--constraints"):
            cons_file = a.split("=", 1)[1] if "=" in a else next(it, "")
            continue
        if a.startswith("-"):
            print(f"sous report constraints: unknown option {a}\n{USAGE}", file=sys.stderr)
            return 64
        pos.append(a)
    if len(pos) != 1 or not os.path.exists(pos[0]):
        print(f"sous report constraints: want one existing path\n{USAGE}", file=sys.stderr)
        return 64
    if cmd == "extract":
        if os.path.isdir(pos[0]):
            print("sous report constraints --extract: want a transcript file, not a directory", file=sys.stderr)
            return 64
        cons = extract(pos[0])
        if as_json:
            json.dump(cons, out, indent=1)
            out.write("\n")
        else:
            for c in cons:
                out.write(f"turn {c['turn']}\t{c['kind']}\t{c['value']}\t{c['quote'][:100]}\n")
            out.write(f"{len(cons)} constraint(s)\n")
        return 0
    return audit(pos[0], cons_file, as_json, out)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
