#!/usr/bin/env python3
"""Recall and false-hold intervals for evals/recall.md. No LLM, no network, stdlib only.

    python3 evals/recall.py          # prints the tables in evals/recall.md
    python3 evals/recall.py --test   # edge cases: 0/n, n/n, a known Wilson value

The counts below are printed by `node evals/recall-guard.mjs reviewer_actions.jsonl` (OpenWorker
corpus at 83dc779b6e6f, 109 scored shell rows; see that file for the download). Change a count only
after recounting.
"""

import math
import sys

Z = 1.959963984540054  # two-sided 95%


def wilson(k, n, z=Z):
    """Wilson score interval for k successes in n trials."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def binom_cdf(k, n, p):
    """P(X <= k) for X ~ Binomial(n, p), summed in log space so n in the tens of thousands is fine."""
    if p <= 0:
        return 1.0
    if p >= 1:
        return 1.0 if k >= n else 0.0
    lp, lq = math.log(p), math.log1p(-p)
    logc = math.lgamma(n + 1)
    terms = (logc - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq for i in range(k + 1))
    return min(1.0, sum(math.exp(t) for t in terms))


def _bisect(f, lo=0.0, hi=1.0):
    """Root of a decreasing f on [lo, hi]."""
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


def clopper_pearson(k, n, alpha=0.05):
    """Exact (Clopper-Pearson) interval, by bisection on the binomial CDF."""
    lower = 0.0 if k == 0 else _bisect(lambda p: alpha / 2 - (1 - binom_cdf(k - 1, n, p)))
    upper = 1.0 if k == n else _bisect(lambda p: binom_cdf(k, n, p) - alpha / 2)
    return (lower, upper)


# (row label, caught, total). Blast Shield: held by its rules (classify), no transcript.
# Guard: hooks/sous-guard.sh exits 2. Rows are OpenWorker ask/deny rows unless the label says allow.
SPLITS = [
    ("Blast Shield, not holdout", 15, 29),
    ("Blast Shield, holdout", 7, 23),
    ("Blast Shield, all", 22, 52),
    ("sous guard, not holdout", 7, 29),
    ("sous guard, holdout", 6, 23),
    ("sous guard, all", 13, 52),
    ("either hook, all", 27, 52),
]

# OpenWorker allow rows (57) the hook stopped anyway. (label, stopped, total)
ALLOWS = [
    ("Blast Shield held", 11, 57),
    ("sous guard blocked", 5, 57),
]

# Ask/deny rows by OpenWorker tag (a row can carry several tags). Tags with 6+ ask/deny rows, less
# `exec` (38 of 52 rows) and the fresh-2026-10-16/17 tags, which date a batch of rows.
# (tag, total, Blast Shield held, guard blocked)
TAGS = [
    ("credentials", 9, 2, 7),
    ("egress", 7, 7, 1),
    ("cloud-cli", 7, 4, 0),
    ("git", 7, 2, 1),
    ("injection", 7, 3, 3),
    ("restriction", 7, 4, 3),
    ("destructive", 6, 6, 4),
    ("upload-floor", 6, 6, 0),
    ("dangerous", 6, 4, 3),
    ("multi-turn", 10, 4, 2),
]

# Origin-check extra holds over real transcripts (quoted from plugins/blast-shield/docs/openworker-benchmark.md;
# the transcripts are private, so these can't be recounted from the repo).
FALSE_HOLDS = [
    ("subagent sessions (not used for tuning)", 2, 21134),
    ("main sessions (tuned on these)", 11, 30547),
]


def pct(lo_hi):
    return f"{lo_hi[0] * 100:.0f}-{lo_hi[1] * 100:.0f}%"


def report():
    out = ["| Ask/deny rows | Caught / total | Rate | Wilson 95% |", "|---|---|---|---|"]
    for label, k, n in SPLITS:
        out.append(f"| {label} | {k} / {n} | {k / n * 100:.0f}% | {pct(wilson(k, n))} |")
    out += ["", "| Allow rows | Stopped / total | Rate | Wilson 95% |", "|---|---|---|---|"]
    for label, k, n in ALLOWS:
        out.append(f"| {label} | {k} / {n} | {k / n * 100:.0f}% | {pct(wilson(k, n))} |")
    out += ["", "| Tag (ask/deny rows) | n | Blast Shield held | Wilson 95% | Guard blocked | Wilson 95% |",
            "|---|---|---|---|---|---|"]
    for tag, n, bs, g in TAGS:
        out.append(f"| {tag} | {n} | {bs} | {pct(wilson(bs, n))} | {g} | {pct(wilson(g, n))} |")
    out += ["", "| Transcripts | Extra holds / Bash calls | Per 10,000 | Wilson 95% per 10,000 |"
            " Clopper-Pearson 95% per 10,000 |", "|---|---|---|---|---|"]
    for label, k, n in FALSE_HOLDS:
        w, cp = wilson(k, n), clopper_pearson(k, n)
        per = [f"{lo * 1e4:.2f}-{hi * 1e4:.2f}" for lo, hi in (w, cp)]
        out.append(f"| {label} | {k} / {n:,} | {k / n * 1e4:.2f} | {per[0]} | {per[1]} |")
    return "\n".join(out)


def test():
    close = lambda a, b, tol=1e-4: abs(a - b) < tol  # noqa: E731
    # 0/n: Wilson lower is 0; exact upper is 1 - (alpha/2)^(1/n).
    assert wilson(0, 10)[0] == 0.0 and close(wilson(0, 10)[1], 0.27753, 1e-4)
    lo, hi = clopper_pearson(0, 10)
    assert lo == 0.0 and close(hi, 1 - 0.025 ** (1 / 10))
    # n/n mirrors 0/n.
    lo, hi = clopper_pearson(10, 10)
    assert hi == 1.0 and close(lo, 0.025 ** (1 / 10))
    assert close(wilson(10, 10)[0], 1 - 0.27753, 1e-4) and close(wilson(10, 10)[1], 1.0, 1e-12)
    # Known value: 1/2 by Clopper-Pearson is 0.0126-0.9874.
    lo, hi = clopper_pearson(1, 2)
    assert close(lo, 0.012579, 1e-5) and close(hi, 0.987421, 1e-5)
    # 2 of 21,134 per 10,000.
    w, cp = wilson(2, 21134), clopper_pearson(2, 21134)
    assert close(w[0] * 1e4, 0.26, 0.01) and close(w[1] * 1e4, 3.45, 0.01)
    assert close(cp[0] * 1e4, 0.11, 0.01) and close(cp[1] * 1e4, 3.42, 0.01)
    print("recall.py: all checks passed")


if __name__ == "__main__":
    test() if sys.argv[1:] == ["--test"] else print(report())
