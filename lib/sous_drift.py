"""Repo facts that live in one place and are quoted elsewhere, checked and, where a
machine can decide, fixed. Each check returns problems; `fix=True` rewrites the
quoting file from its source and checks again.

Fixed:  marketplace and gemini-extension versions (from plugin.json), docs/demo.txt
        (from docs/demo.sh), docs/demo.svg (from docs/demo_svg.py), the README demo
        block (from docs/demo.txt), a suite missing from CONTRIBUTING.md or ci.yml.
Named:  the CHANGELOG top entry, the README concept line and toolkit table, --help.
        Each needs a person to say which side is right.

    python3 lib/sous_drift.py [REPO] [--fix]     exit 1 while any problem is left
"""
import glob
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile

DEMO_LEAD = "Real output from `bash docs/demo.sh`"
CI = ".github/workflows/ci.yml"
# New suites' CI steps go before this step, which every layout of ci.yml keeps.
CI_ANCHOR = "      - name: python syntax\n"


def _read(r, rel):
    with open(os.path.join(r, rel)) as f:
        return f.read()


def _write(r, rel, text):
    """Write via a temp file and rename: a kill mid-write never leaves half a file."""
    path = os.path.join(r, rel)
    fd, tmp = tempfile.mkstemp(prefix=".sous-", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException:
        os.path.exists(tmp) and os.unlink(tmp)
        raise


def _run(r, argv):
    return subprocess.run(argv, cwd=r, capture_output=True, text=True, check=True).stdout


def versions(r, fix):
    v = json.loads(_read(r, ".claude-plugin/plugin.json"))["version"]
    out = []
    mkt = json.loads(_read(r, ".claude-plugin/marketplace.json"))
    for p in mkt["plugins"]:
        if p["name"] == "sous" and p.get("version") != v:
            out.append(f"marketplace.json sous version {p.get('version')} is not plugin.json's {v}")
            p["version"] = v
    if out and fix:
        _write(r, ".claude-plugin/marketplace.json", json.dumps(mkt, indent=2, ensure_ascii=False) + "\n")
    gem = json.loads(_read(r, "gemini-extension.json"))
    if gem.get("version") != v:
        out.append(f"gemini-extension.json version {gem.get('version')} is not plugin.json's {v}")
        if fix:
            gem["version"] = v
            _write(r, "gemini-extension.json", json.dumps(gem, indent=2, ensure_ascii=False) + "\n")
    return out


def changelog(r, fix):
    v = json.loads(_read(r, ".claude-plugin/plugin.json"))["version"]
    heads = re.findall(r"^## (\S+)", _read(r, "CHANGELOG.md"), re.M)
    if "Unreleased" in heads[1:]:
        return ["CHANGELOG.md: \"Unreleased\" is not the first heading"]
    top = next((h for h in heads if h != "Unreleased"), None)
    return [] if top == v else [f"CHANGELOG.md top entry {top} is not plugin.json's {v} (write the entry by hand)"]


def generated(r, fix):
    out = []
    for rel, argv in (("docs/demo.txt", ["bash", "docs/demo.sh"]),
                      ("docs/demo.svg", [sys.executable, "docs/demo_svg.py"])):
        want = _run(r, argv)
        if _read(r, rel) != want:
            out.append(f"{rel} is not what {argv[-1]} prints")
            if fix:
                _write(r, rel, want)
    return out


def readme_demo(r, fix):
    demo = _read(r, "docs/demo.txt").rstrip("\n")
    readme = _read(r, "README.md")
    if demo in readme:
        return []
    m = re.search(re.escape(DEMO_LEAD) + r".*?\n```text\n(.*?)\n```", readme, re.S)
    if not m:
        return [f"README.md does not quote docs/demo.txt, and has no ```text block after \"{DEMO_LEAD}\""]
    if fix:
        _write(r, "README.md", readme[:m.start(1)] + demo + readme[m.end(1):])
    return ["README.md demo block is not docs/demo.txt"]


def readme_marketplace(r, fix):
    m = json.loads(_read(r, ".claude-plugin/marketplace.json"))
    text = _read(r, "README.md")
    out = []
    paras = text.split("\n\n")
    if paras[0] != "# sous" or paras[1] != m["description"]:
        out.append("README.md concept line is not the marketplace description (pick one and copy it)")
    if "\n## The toolkit\n" not in text:
        return out + ["README.md has no \"## The toolkit\" section"]
    table = text.split("\n## The toolkit\n", 1)[1].split("\n## ", 1)[0]
    rows = {re.match(r"\| \[([\w-]+)\]", ln).group(1): ln for ln in table.splitlines() if re.match(r"\| \[", ln)}
    names = sorted(p["name"] for p in m["plugins"])
    if sorted(rows) != names:
        out.append(f"README.md toolkit rows {sorted(rows)} are not the marketplace plugins {names}")
    src = {p["name"]: p["source"] for p in m["plugins"]}
    for name, row in rows.items():
        if name not in src:
            continue
        # a plugin in a subfolder links to that folder; sous itself and pinned repos link to their repo
        s = src[name]
        home = f"({s[2:]})" if isinstance(s, str) and s != "./" else f"(https://github.com/OrenSegal/{name})"
        if home not in row:
            out.append(f"README.md toolkit row {name} does not link {home}")
        if f"`claude plugin install {name}@{m['name']}`" not in row:
            out.append(f"README.md toolkit row {name} lacks its install line")
    return out


def suites(r, fix):
    """Every tests/*.test.sh runs in CI on bash and on macOS bash 3.2, and is listed for contributors."""
    ci, contrib = _read(r, CI), _read(r, "CONTRIBUTING.md")
    out, ci_add, contrib_add = [], [], []
    for t in sorted(glob.glob(os.path.join(r, "tests", "*.test.sh"))):
        rel = "tests/" + os.path.basename(t)
        if not re.search(r"(?<!/bin/)bash " + re.escape(rel), ci) or "/bin/bash " + rel not in ci:
            out.append(f"{rel} does not run on bash and bash 3.2 in {CI}")
            ci_add.append(rel)
        if "bash " + rel not in contrib:
            out.append(f"{rel} is not in CONTRIBUTING.md")
            contrib_add.append(rel)
    if fix and contrib_add:
        last = list(re.finditer(r"^bash tests/.*\n", contrib, re.M))
        if last:
            at = last[-1].end()
            _write(r, "CONTRIBUTING.md", contrib[:at] + "".join(f"bash {t}\n" for t in contrib_add) + contrib[at:])
    if fix and ci_add and CI_ANCHOR in ci:
        steps = "".join(
            f"      - name: {t}\n        run: bash {t}\n"
            f"      - name: {t} on bash 3.2 (macOS system bash)\n        if: runner.os == 'macOS'\n"
            f"        run: /bin/bash {t}\n" for t in ci_add)
        _write(r, CI, ci.replace(CI_ANCHOR, steps + CI_ANCHOR, 1))
    return out


def help_text(r, fix):
    sous = os.path.join(r, "bin", "sous")
    options = runpy.run_path(sous, run_name="sous_cli")["OPTIONS"]
    text = _run(r, [sys.executable, sous, "--help"])
    out = []
    for cmd, opts in options.items():
        if not re.search(r"^  sous " + re.escape(cmd) + r"\b", text, re.M):
            out.append(f"sous --help does not name `{cmd}` (add it to the docstring in bin/sous)")
        out += [f"sous --help does not name `{cmd} {o.rstrip('=')}`" for o in sorted(opts) if o.rstrip("=") not in text]
    return out


CHECKS = (versions, changelog, generated, readme_demo, readme_marketplace, suites, help_text)


def drift(r, fix=False):
    """Problems left after an optional fix pass. Fixing twice changes nothing."""
    if fix:
        for c in CHECKS:
            c(r, True)
    return [p for c in CHECKS for p in c(r, False)]


def main(argv):
    fix = "--fix" in argv
    pos = [a for a in argv if a != "--fix"]
    r = os.path.realpath(pos[0] if pos else os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    left = drift(r, fix)
    for p in left:
        print("drift:", p)
    if left and not fix:
        print("Run `python3 lib/sous_drift.py --fix` to fix what a machine can.")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
