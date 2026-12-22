"""Fail when a listed plugin changed after its version was last set, because
`claude plugin update` then skips it. Needs full history; the release workflow runs this.

    python3 lib/stale_versions.py
"""
import json
import subprocess
import sys


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def stale():
    out = []
    for p in json.load(open(".claude-plugin/marketplace.json"))["plugins"]:
        src = p["source"]
        if not isinstance(src, str) or src == "./":
            continue  # sous itself is held to the tag; pinned repos have their own releases
        manifest = f"{src[2:]}/.claude-plugin/plugin.json"
        bumped = _git("log", "-1", "--format=%h", '-G"version"', "--", manifest)
        if _git("diff", "--name-only", bumped, "HEAD", "--", src):
            out.append(f"{p['name']} changed after {bumped} set its version to {p['version']}")
    return out


if __name__ == "__main__":
    left = stale()
    print("\n".join(left) or "every changed plugin has a new version")
    sys.exit(1 if left else 0)
