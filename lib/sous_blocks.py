"""The guard's block log and what `sous report` says about it. The bash guard writes
epoch<TAB>reason<TAB>project dir<TAB>redacted command per block, and one byte per allowed command to
<log>.allowed.YYYYMMDD; these are the readers. The log path is passed in, never read
from the environment here, so tests don't need a HOME."""
import collections
import glob
import os
import shlex
import time

# The same path the guard defaults to (hooks/sous-guard.sh); tests/ssot.test.sh holds them together.
DEFAULT_LOG = os.path.expanduser("~/.claude/sous/blocks.tsv")

REPORT_LOOP = """
How to act on this (the guard improves only through the corpus):
  false positive  in this project only: add `allow <rule-id> <ERE>` to
                  .claude/hooks/sous.rules (you write it; the agent can't), the
                  ERE matching the whole command. For everyone: add the command
                  as `check 0` in tests/adversarial.test.sh, watch it fail, then
                  narrow the rule until it passes
  bypass seen     add it as `check 2` first (red), then widen the rule (green)
  rows            `sous report --corpus` prints each blocked command as a quoted
                  `check 2` row to start from (it writes nothing)
  rule never      a rule with zero hits for months is a candidate to delete;
  fires           fewer rules = faster guard, less to trust
Then upstream the change to sous and rerun `sous install` everywhere it's vendored.
"""


def rows(log):
    """(epoch, reason, project dir or None) per guard block. Rows from a guard
    before the third column have no directory."""
    if log == "off" or not os.path.isfile(log):
        return []
    out = []
    with open(log, errors="replace") as f:
        for line in f:
            cols = line.rstrip("\n").split("\t")
            if len(cols) >= 2 and cols[0].isdigit() and cols[1]:
                out.append((int(cols[0]), cols[1], cols[2] if len(cols) > 2 and cols[2] else None))
    return out


def commands(log, days, n=10):
    """(short reason, redacted command) for the last `n` blocks in the last `days`
    days that carry the command column (guards before it wrote three columns)."""
    if log == "off" or not os.path.isfile(log):
        return []
    cutoff = time.time() - days * 86400
    out = []
    with open(log, errors="replace") as f:
        for line in f:
            cols = line.rstrip("\n").split("\t")
            if len(cols) >= 4 and cols[0].isdigit() and int(cols[0]) >= cutoff and cols[1] and cols[3]:
                rule = f" [rule {cols[4]}]" if len(cols) > 4 and cols[4] else ""
                out.append((short_reason(cols[1]) + rule, cols[3]))
    return out[-n:]


def short_reason(reason):
    return reason.replace("BLOCKED (sous): ", "").split(".")[0]


def reasons(log, days):
    """Short reason per block in the last `days` days."""
    cutoff = time.time() - days * 86400
    return [short_reason(reason) for ts, reason, _ in rows(log) if ts >= cutoff]


def count_allowed(log, days):
    """Allowed commands the guard saw: one byte per command in <log>.allowed.YYYYMMDD."""
    if log == "off":
        return 0
    cutoff = time.strftime("%Y%m%d", time.localtime(time.time() - days * 86400))
    total = 0
    for path in glob.glob(glob.escape(log) + ".allowed.*"):
        day = path.rsplit(".", 1)[-1]
        if day.isdigit() and day >= cutoff:
            total += os.path.getsize(path)
    return total


def percent_blocked(blocked, allowed):
    """Share of commands the guard stopped; a block rate, not a false-positive rate."""
    return 100 * blocked / (blocked + allowed)


def corpus(log, days):
    """Candidate rows for tests/adversarial.test.sh, one per distinct logged command,
    most blocked first. Each is `check 2`, which pins today's block; turn it into
    `check 0` if it was a false positive, then narrow the rule. Proposals only:
    nothing is written. The command was written by the agent the guard stopped, so
    it is shell-quoted whole; a masked (***) or cut command can't reproduce the
    block and is counted, not printed."""
    if log == "off" or not os.path.isfile(log):
        return []
    cutoff = time.time() - days * 86400
    seen = collections.Counter()
    rule = {}
    with open(log, errors="replace") as f:
        for line in f:
            cols = line.rstrip("\n").split("\t")
            if len(cols) >= 4 and cols[0].isdigit() and int(cols[0]) >= cutoff and cols[3]:
                seen[cols[3]] += 1
                rule[cols[3]] = cols[4] if len(cols) > 4 and cols[4] else short_reason(cols[1])
    out, masked = [], 0
    for cmd, n in seen.most_common():
        if "***" in cmd or "[redacted" in cmd or len(cmd) >= 200:
            masked += n
            continue
        out.append(f"check 2 {shlex.quote(cmd)}  # {n}x, {rule[cmd]}")
    if masked:
        out.append(f"# {masked} more block(s) had masked or cut commands and can't be replayed")
    return out


def render_report(log, days):
    found = reasons(log, days)
    allowed = count_allowed(log, days)
    rate = f", {allowed} allowed ({percent_blocked(len(found), allowed):.1f}% blocked)" if allowed else ""
    lines = [f"sous report: {len(found)} blocks{rate} in the last {days} days ({log})\n"]
    lines += [f"  {n:5d}  {reason}" for reason, n in collections.Counter(found).most_common()]
    recent = commands(log, days)
    if recent:
        lines += ["", "Recent blocked commands (redacted, newest last):"]
        lines += [f"  {reason}: {cmd}" for reason, cmd in recent]
    return "\n".join(lines) + "\n" + REPORT_LOOP
