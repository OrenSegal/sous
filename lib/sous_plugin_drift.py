"""Plugin drift: how often a plugin update changes what can run, with no version bump.

Walks the first-parent git history of a marketplace or plugin repo. For each plugin
and each commit that touches it, it asks two things:
  exec  did the commit change the executable surface: a file under hooks/ or bin/,
        .mcp.json, .lsp.json, the hooks / mcpServers / lspServers of plugin.json or
        of the marketplace entry, a file a hook or server command names (and code
        files next to it), or a command, agent or skill that runs shell
        (an inline !`cmd`, or a changed tool request that names Bash)
  bump  did the version change: the plugin.json version, or the marketplace entry's
        version only when plugin.json has none. Claude Code keys updates on the
        plugin.json version and ignores a marketplace-only bump when plugin.json has
        one; a plugin with no version at all is keyed by commit and gets every change,
        so it is reported as its own class ("tracks HEAD"), not as unbumped
A release is the run of a plugin's updates up to and including a commit that bumps
its version; the updates after the last bump form an open release. An exec change
"has a bump" when its release closes with one (git keeps no push record, so the
release stands in for the push), and "has a bump in the same commit" when the
commit itself bumps. The surface follows `sous accept` (hooks, bin/, MCP servers,
hook-named files, tool requests), read from git blobs instead of an install dir.
Pure functions plus git; stdlib only, no sous imports.
"""
import csv
import json
import math
import os
import random
import re
import subprocess
import sys
import time

MARKETPLACE = ".claude-plugin/marketplace.json"
MANIFEST = ".claude-plugin/plugin.json"
EXEC_KEYS = ("hooks", "mcpServers", "lspServers")
NAMED = re.compile(r"\$\{?CLAUDE_PLUGIN_ROOT\}?/([^\s\"';&|<>()`$]+)")
INLINE_SHELL = re.compile(r"!`[^`\n]+`")
CODE_EXT = (".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".rb", ".pl", ".go",
            ".ps1", ".lua", ".php")
DOC_DIRS = ("commands/", "agents/", "skills/")
DAY = 86400
DOC_EXT = (".md", ".txt", ".rst", ".png", ".jpg", ".jpeg", ".gif", ".svg")
# What a server runs: as in `sous accept`, names, descriptions and other labels do not count.
SERVER_KEYS = ("command", "args", "url", "type", "cwd")
KINDS = ("hooks", "bin", "mcp", "lsp", "manifest", "script", "shell")


class GitError(Exception):
    pass


def git(repo, *args):
    res = subprocess.run(["git", "-C", repo, "-c", "core.quotepath=off", *args], capture_output=True)
    if res.returncode != 0:
        raise GitError(res.stderr.decode(errors="replace").strip() or f"git {args[0]} failed")
    return res.stdout.decode(errors="replace")


class Blobs:
    """One `git cat-file --batch` process: blob(commit, path) -> bytes or None."""

    def __init__(self, repo):
        self.p = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.cache = {}

    def get(self, commit, path):
        if "\n" in path:
            return None
        key = (commit, path)
        if key not in self.cache:
            self.p.stdin.write(f"{commit}:{path}\n".encode())
            self.p.stdin.flush()
            head = self.p.stdout.readline().split()
            if len(head) != 3 or head[-1] in (b"missing", b"ambiguous"):  # "<name> missing"; names may hold spaces
                self.cache[key] = None
            else:
                data = self.p.stdout.read(int(head[2]))
                self.p.stdout.read(1)
                self.cache[key] = data if head[1] == b"blob" else None
            if len(self.cache) > 4096:
                self.cache.clear()
        return self.cache.get(key)

    def json(self, commit, path):
        data = self.get(commit, path) if commit else None
        if data is None:
            return None
        try:
            out = json.loads(data.decode("utf-8-sig", errors="replace"))
        except ValueError:
            return {}  # present but unreadable: it exists, it declares nothing we can read
        return out if isinstance(out, dict) else {}

    def text(self, commit, path):
        data = self.get(commit, path) if commit else None
        return None if data is None else data.decode(errors="replace")

    def close(self):
        try:
            self.p.stdin.close()
        finally:
            self.p.wait()


def commits(repo, ref="HEAD"):
    """[(sha, unix_time, [paths], {new: old})] oldest first, first parent only, merges
    diffed against their first parent. A rename lists both paths and maps new to old."""
    out = git(repo, "log", "--first-parent", "--diff-merges=first-parent", "-M", "--name-status",
              "--reverse", "--format=%x01%H %ct", ref)
    res = []
    for chunk in out.split("\x01")[1:]:
        lines = chunk.split("\n")
        sha, ts = lines[0].split()
        paths, moves = [], {}
        for ln in lines[1:]:
            f = ln.split("\t")
            if len(f) == 3 and f[0][:1] in "RC":
                paths += [f[1], f[2]] if f[0][0] == "R" else [f[2]]
                moves[f[2]] = f[1]
            elif len(f) == 2:
                paths.append(f[1])
        res.append((sha, int(ts), paths, moves))
    return res


def _dict(x):
    return x if isinstance(x, dict) else {}


def _norm(p):
    p = os.path.normpath(p).replace(os.sep, "/")
    return "" if p == "." else p


def marketplace_entries(data):
    """({root: [entry, ...]}, external_count) from a parsed marketplace.json."""
    data = _dict(data)
    base = _dict(data.get("metadata")).get("pluginRoot")
    base = base if isinstance(base, str) else ""
    local, external = {}, 0
    plugins = data.get("plugins")
    for p in plugins if isinstance(plugins, list) else []:
        if not isinstance(p, dict):
            continue
        src = p.get("source")
        if isinstance(src, str):
            rel = src if src.startswith("./") or src in (".", "./") else os.path.join(base, src)
            root = _norm(rel)
            if root.startswith(".."):
                continue
            local.setdefault(root, []).append(p)
        elif src is not None:
            external += 1
    return local, external


def server_shapes(data):
    """{name: what it runs} for an MCP or LSP map (wrapped in mcpServers or flat); a
    value that is not a map (a path, a list) is kept as is."""
    if not isinstance(data, dict):
        return data
    if isinstance(data.get("mcpServers"), dict):
        data = data["mcpServers"]
    out = {}
    for name, spec in data.items():
        if isinstance(spec, dict):
            out[name] = {k: spec.get(k) for k in SERVER_KEYS if spec.get(k) is not None}
            for k in ("env", "headers"):
                if isinstance(spec.get(k), dict):
                    out[name][k] = sorted(spec[k])  # keys only: values are often secrets or local paths
        else:
            out[name] = spec
    return out


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def _paths_decl(decl):
    """Path strings in a manifest hooks / mcpServers / lspServers value."""
    items = decl if isinstance(decl, list) else [decl]
    return [_norm(d) for d in items if isinstance(d, str)]


def _frontmatter_tools(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    out, grab = [], False
    for ln in lines[1:]:
        if ln.strip() == "---":
            break
        if re.match(r"(allowed-tools|tools)\s*:", ln):
            out.append(ln.strip())
            grab = True
        elif grab and re.match(r"\s+\S|-", ln):
            out.append(ln.strip())
        else:
            grab = False
    return "\n".join(out)


class PluginState:
    """What one plugin root declares at one commit."""

    def __init__(self, pj=None, mk=None):
        self.pj, self.mk = pj, mk or []
        self.cfg_paths, self.hook_paths, self.mcp_paths, self.lsp_paths = set(), set(), set(), set()
        self.named = set()

    @property
    def exists(self):
        return self.pj is not None or bool(self.mk)

    def version(self):
        """The version the client keys on: plugin.json's, else the marketplace entry's, else None."""
        v = _dict(self.pj).get("version")
        if v is not None:
            return str(v)
        mk = [str(e.get("version")) for e in self.mk if e.get("version") is not None]
        return None if not mk else mk[0] if len(mk) == 1 else "|".join(mk)

    def exec_decl(self):
        """The exec keys of plugin.json and of the marketplace entries, for comparison."""
        # a set: the same declaration copied from the marketplace entry into plugin.json runs nothing new
        decl = sorted({json.dumps([k, d[k] if k == "hooks" else server_shapes(d[k])], sort_keys=True, default=str)
                       for d in [_dict(self.pj)] + self.mk for k in EXEC_KEYS if d.get(k) is not None})
        return "\n".join(decl)  # only declared values: an entry that adds no exec key changes nothing

    def load_config(self, blobs, commit, root):
        """Read the hook, MCP and LSP files this plugin declares at commit."""
        def at(rel):
            return f"{root}/{rel}" if root else rel
        pj = _dict(self.pj)
        decls = [pj] + self.mk
        self.hook_paths = {"hooks/hooks.json"} | {p for d in decls for p in _paths_decl(d.get("hooks"))}
        self.mcp_paths = {".mcp.json"} | {p for d in decls for p in _paths_decl(d.get("mcpServers"))}
        self.lsp_paths = {".lsp.json"} | {p for d in decls for p in _paths_decl(d.get("lspServers"))}
        self.cfg_paths = self.hook_paths | self.mcp_paths | self.lsp_paths
        strings = [s for d in decls for k in EXEC_KEYS for s in _strings(d.get(k))]
        for rel in sorted(self.cfg_paths):
            text = blobs.text(commit, at(rel))
            if text is not None:
                strings.append(text)
        named = set()
        for s in strings:
            for m in NAMED.findall(s):
                n = _norm(m.rstrip("/\\"))
                if n and not n.startswith(".."):
                    named.add(n)
        self.named = named


def classify(rel, before, after, blobs, parent, commit, root, moves=None):
    """The exec kind of one changed path inside a plugin, or None. moves maps a
    renamed path to its old path, so a moved command is compared with itself."""
    moves = moves or {}
    named = before.named | after.named
    if rel in before.hook_paths or rel in after.hook_paths:
        return "hooks"
    if rel.startswith(("hooks/", "bin/")) and (not rel.lower().endswith(DOC_EXT) or rel in named):
        return rel.split("/")[0]  # docs and images under hooks/ or bin/ do not run
    for kind, paths in (("mcp", before.mcp_paths | after.mcp_paths), ("lsp", before.lsp_paths | after.lsp_paths)):
        if rel in paths:
            full = f"{root}/{rel}" if root else rel
            old, new = blobs.json(parent, moves.get(full, full)), blobs.json(commit, full)
            return kind if server_shapes(old) != server_shapes(new) else None
    named = before.named | after.named
    if rel in named or any(rel.startswith(n + "/") for n in named):
        return "script"
    if rel.endswith(CODE_EXT):
        d = os.path.dirname(rel)
        if any(os.path.dirname(n) == d for n in named):
            return "script"  # a sibling the named script can import
    if rel.endswith(".md") and rel.startswith(DOC_DIRS):
        full = f"{root}/{rel}" if root else rel
        if full in moves.values() and blobs.text(commit, full) is None:
            return None  # the old side of a move: the new side carries the comparison
        old, new = blobs.text(parent, moves.get(full, full)) or "", blobs.text(commit, full) or ""
        if sorted(set(INLINE_SHELL.findall(old))) != sorted(set(INLINE_SHELL.findall(new))):
            return "shell"  # the !`cmd` lines it runs changed, not only its prose
        t_old, t_new = _frontmatter_tools(old), _frontmatter_tools(new)
        if t_old != t_new and ("Bash" in t_old or "Bash" in t_new):
            return "shell"
    return None


def _owner(path, roots):
    """The deepest plugin root that holds path, or None."""
    parts = path.split("/")
    for i in range(len(parts) - 1, 0, -1):
        cand = "/".join(parts[:i])
        if cand in roots:
            return cand
    return "" if "" in roots else None


def analyze(repo, ref="HEAD"):
    """Walk one repo. Returns a dict with per-plugin update records."""
    history = commits(repo, ref)
    blobs = Blobs(repo)
    try:
        return _walk(repo, history, blobs)
    finally:
        blobs.close()


def _walk(repo, history, blobs):
    # Pass 1: every plugin root that ever existed (a plugin.json, or a local marketplace source).
    mk_states, roots, external = {}, set(), 0
    for sha, _, paths, _ in history:
        for p in paths:
            if p == MANIFEST:
                roots.add("")
            elif p.endswith("/" + MANIFEST):
                roots.add(p[: -len(MANIFEST) - 1])
        if MARKETPLACE in paths:
            local, ext = marketplace_entries(blobs.json(sha, MARKETPLACE))
            mk_states[sha] = local
            roots.update(local)
            external = ext
    # A marketplace lists what it ships: when it lists local plugins, a plugin.json dir it never
    # lists (a vendored copy, a test fixture) is not something a user installs from it.
    listed = {r for local in mk_states.values() for r in local}
    if listed:
        roots = listed
    # Pass 2: walk commits, keep each plugin's state, record its updates.
    state = {r: PluginState() for r in roots}
    mk_now, parent = {}, None
    records = {r: [] for r in roots}
    for sha, ts, paths, moves in history:
        touched = {}
        for p in paths:
            if p == MARKETPLACE:
                continue
            r = _owner(p, roots)
            if r is not None:
                touched.setdefault(r, []).append(p[len(r) + 1:] if r else p)
        mk_new = mk_states.get(sha, mk_now)
        if mk_new is not mk_now:
            for r in roots:
                if json.dumps(mk_new.get(r), sort_keys=True, default=str) != \
                        json.dumps(mk_now.get(r), sort_keys=True, default=str):
                    touched.setdefault(r, [])
        for r, rels in touched.items():
            before = state[r]
            pj = blobs.json(sha, f"{r}/{MANIFEST}" if r else MANIFEST) if MANIFEST in rels else before.pj
            after = PluginState(pj, mk_new.get(r))
            after.cfg_paths, after.hook_paths = before.cfg_paths, before.hook_paths
            after.mcp_paths, after.lsp_paths, after.named = before.mcp_paths, before.lsp_paths, before.named
            reload = MANIFEST in rels or mk_new.get(r) != before.mk or any(
                rel in before.cfg_paths or rel.startswith("hooks/") for rel in rels)
            if reload:
                after.load_config(blobs, sha, r)
            state[r] = after
            if not before.exists or not after.exists:
                continue  # created or removed: not an update
            kinds = set()
            if after.exec_decl() != before.exec_decl():
                kinds.add("manifest")
            for rel in rels:
                k = classify(rel, before, after, blobs, parent, sha, r, moves)
                if k:
                    kinds.add(k)
            v_old, v_new = before.version(), after.version()
            bump = v_new is not None and v_new != v_old
            versioned = v_old is not None
            # a commit that only edits a version (plugin.json or the entry) or the entry's text is a release
            # event, not an update: some repos bump every plugin on every commit
            meta = {k: v for k, v in _dict(after.pj).items() if k != "version"} != \
                {k: v for k, v in _dict(before.pj).items() if k != "version"}
            content = bool(kinds) or meta or any(rel != MANIFEST for rel in rels)
            records[r].append({"sha": sha, "ts": ts, "kinds": sorted(kinds), "bump": bump, "versioned": versioned,
                               "content": content})
        mk_now, parent = mk_new, sha
    plugins = []
    for r in sorted(roots):
        recs = records[r]
        if not recs and not state[r].exists:
            continue
        # release windows: a run of updates closed by a bump; the tail after the last bump is open
        bump_ts = None
        for rec in reversed(recs):
            if rec["bump"]:
                bump_ts = rec["ts"]
            rec["release_bumped"] = bump_ts is not None
            rec["lag"] = None if bump_ts is None else bump_ts - rec["ts"]
        name = _dict(state[r].pj).get("name") or (state[r].mk[0].get("name") if state[r].mk else None) \
            or (os.path.basename(r) if r else "(root)")
        plugins.append({"root": r or ".", "name": str(name), "updates": recs})
    url = ""
    try:
        url = git(repo, "config", "--get", "remote.origin.url").strip()
    except GitError:
        pass
    stamps = [u["ts"] for p in plugins for u in p["updates"] if u["content"]]
    return {"repo": repo, "url": _public_url(url), "commits": len(history),
            "updates_from": min(stamps, default=0), "updates_to": max(stamps, default=0),
            "first": history[0][:2] if history else None, "last": history[-1][:2] if history else None,
            "external_entries": external, "plugins": plugins}


def _public_url(url):
    """Drop any user:password@ from a remote URL."""
    return re.sub(r"//[^/@]+@", "//", url)


def wilson(k, n, z=1.96):
    """Wilson score interval for k of n, as (low, high) fractions; (0, 0) for n = 0."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def repo_bootstrap(pairs, rounds=2000, seed=0):
    """95% interval for sum(k)/sum(n) when whole repos are resampled: updates in one repo
    are not independent, so this is wider than Wilson when a few repos dominate."""
    pairs = [(k, n) for k, n in pairs if n]
    if len(pairs) < 2:
        return None
    rng, ratios = random.Random(seed), []
    for _ in range(rounds):
        draw = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        n = sum(x[1] for x in draw)
        ratios.append(sum(x[0] for x in draw) / n)
    ratios.sort()
    return ratios[int(0.025 * rounds)], ratios[int(0.975 * rounds) - 1]


def summarize(result):
    """Counts for one analyzed repo."""
    s = {"plugins": len(result["plugins"]), "plugins_updated": 0, "plugins_exec": 0,
         "updates": 0, "exec": 0, "uexec": 0, "plugins_uexec": 0, "releases": 0,
         "releases_exec": 0, "releases_exec_unbumped": 0, "kinds": {k: 0 for k in KINDS},
         "kinds_unbumped": {k: 0 for k in KINDS}, "vexec": 0, "vexec_unbumped": 0, "vexec_unbumped_commit": 0,
         "vexec_unbumped_1d": 0, "plugins_vexec": 0, "plugins_vexec_unbumped": 0}
    for p in result["plugins"]:
        events = p["updates"]
        recs = [u for u in events if u["content"]]
        ex = [u for u in recs if u["kinds"]]
        s["plugins_updated"] += bool(recs)
        s["updates"] += len(recs)
        s["exec"] += len(ex)
        s["plugins_exec"] += bool(ex)
        vex = [u for u in ex if u["versioned"]]
        uex = [u for u in ex if not u["versioned"]]  # tracks HEAD: the client delivers every change
        s["uexec"] += len(uex)
        s["plugins_uexec"] += bool(uex)
        s["vexec"] += len(vex)
        s["vexec_unbumped"] += sum(not u["release_bumped"] for u in vex)
        s["vexec_unbumped_commit"] += sum(not u["bump"] for u in vex)
        s["vexec_unbumped_1d"] += sum(u["lag"] is None or u["lag"] > DAY for u in vex)
        s["plugins_vexec"] += bool(vex)
        s["plugins_vexec_unbumped"] += any(not u["release_bumped"] for u in vex)
        for u in vex:
            for k in u["kinds"]:
                s["kinds"][k] += 1
                s["kinds_unbumped"][k] += not u["release_bumped"]
        release = []
        for u in events:
            release.append(u)
            if (u["bump"] or u is events[-1]) and any(x["content"] for x in release):
                s["releases"] += 1
                if any(x["kinds"] and x["versioned"] for x in release):
                    s["releases_exec"] += 1
                    s["releases_exec_unbumped"] += not u["bump"]
            if u["bump"]:
                release = []
    return s


def add(total, s):
    for k, v in s.items():
        if isinstance(v, dict):
            sub = total.setdefault(k, {})
            for kk, vv in v.items():
                sub[kk] = sub.get(kk, 0) + vv
        else:
            total[k] = total.get(k, 0) + v
    return total


def _date(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts)) if ts else ""


def _pct(k, n):
    lo, hi = wilson(k, n)
    return f"{100 * k / n:.1f}% (95% CI {100 * lo:.1f}-{100 * hi:.1f}%)" if n else "n/a (n = 0)"


CSV_COLS = ("repo", "url", "first_commit", "last_commit", "updates_from", "updates_to", "commits", "plugins",
            "plugins_updated", "updates", "exec", "uexec", "plugins_uexec", "vexec", "vexec_unbumped",
            "vexec_unbumped_commit", "vexec_unbumped_1d", "plugins_vexec", "plugins_vexec_unbumped",
            "releases_exec", "releases_exec_unbumped", "external_entries")


def _row(name, r, s):
    first, last = r.get("first") or ("", 0), r.get("last") or ("", 0)
    vals = {"repo": name, "url": r.get("url", ""), "first_commit": first[0][:12], "last_commit": last[0][:12],
            "updates_from": _date(r.get("updates_from")), "updates_to": _date(r.get("updates_to")),
            "commits": r.get("commits", 0), "external_entries": r.get("external_entries", 0)}
    vals.update({k: s.get(k, 0) for k in CSV_COLS if k not in vals})
    return vals


def _name(r):
    return os.path.basename(r["repo"].rstrip("/"))


def report(results, errors, total):
    """The text report: per repo, then the totals. The headline is the versioned line."""
    t, out = total, []
    first = min((r["updates_from"] for r in results if r["updates_from"]), default=0)
    last = max((r["updates_to"] for r in results), default=0)
    out.append(f"sous plugin-drift: {len(results)} repo(s), plugin updates {_date(first)} to {_date(last)}")
    out.append(f"  {'repo':<44} {'plugins':>7} {'updates':>7} {'exec':>5} {'versioned':>9} {'no bump':>7}")
    for r in results:
        s = r["summary"]
        out.append(f"  {_name(r)[:44]:<44} {s['plugins']:>7} {s['updates']:>7} {s['exec']:>5} "
                   f"{s['vexec']:>9} {s['vexec_unbumped']:>7}")
    out += [f"  skip  {e['repo']}: {e['error']}" for e in errors]
    if not results:
        return "\n".join(out)
    out.append(f"total: {t['updates']} plugin updates in {t['plugins_updated']} of {t['plugins']} plugins; "
               f"{t['exec']} changed the exec surface, {t['vexec']} of them in a plugin that had a version")
    out.append(f"  versioned exec changes with no version bump in their release: {t['vexec_unbumped']} of "
               f"{t['vexec']} = {_pct(t['vexec_unbumped'], t['vexec'])}")
    out.append(f"    no bump in the same commit: {t['vexec_unbumped_commit']} of {t['vexec']} = "
               f"{_pct(t['vexec_unbumped_commit'], t['vexec'])}")
    out.append(f"    no bump within 24h: {t['vexec_unbumped_1d']} of {t['vexec']} = "
               f"{_pct(t['vexec_unbumped_1d'], t['vexec'])}")
    out.append(f"    plugins that shipped one: {t['plugins_vexec_unbumped']} of {t['plugins_vexec']} = "
               f"{_pct(t['plugins_vexec_unbumped'], t['plugins_vexec'])}")
    out.append(f"  unversioned (tracks HEAD; gets every change), not counted above: {t['uexec']} exec changes "
               f"in {t['plugins_uexec']} plugins")
    out.append(f"  releases with an exec change that never closed with a bump: {t['releases_exec_unbumped']} of "
               f"{t['releases_exec']} = {_pct(t['releases_exec_unbumped'], t['releases_exec'])}")
    out.append("  by kind (versioned exec updates / no bump in release): " + ", ".join(
        f"{k} {t['kinds'][k]}/{t['kinds_unbumped'][k]}" for k in KINDS))
    return "\n".join(out)


def main(argv):
    as_json = "--json" in argv
    as_csv = "--csv" in argv
    dirs = [a for a in argv if not a.startswith("--")]
    bad = [a for a in argv if a.startswith("--") and a not in ("--json", "--csv")]
    if bad or not dirs or (as_json and as_csv):
        print("usage: sous plugin-drift [--json|--csv] REPO_DIR...", file=sys.stderr)
        return 64
    results, errors, total, roots = [], [], {}, {}
    for d in dirs:
        if not os.path.isdir(d):
            errors.append({"repo": d, "error": "no such directory"})
            continue
        try:
            r = analyze(d)
        except GitError as e:
            errors.append({"repo": d, "error": str(e)})
            continue
        first_sha = r["first"][0] if r["first"] else None
        if first_sha in roots:  # a fork or mirror shares the history: count it once
            errors.append({"repo": d, "error": f"same first commit as {roots[first_sha]} (fork or mirror)"})
            continue
        roots[first_sha] = d
        r["summary"] = summarize(r)
        add(total, r["summary"])
        results.append(r)
    first = min((r["updates_from"] for r in results if r["updates_from"]), default=0)
    last = max((r["updates_to"] for r in results), default=0)
    k, n = total.get("vexec_unbumped", 0), total.get("vexec", 0)
    lo, hi = wilson(k, n)
    boots = {key: repo_bootstrap([(r["summary"][key], r["summary"]["vexec"]) for r in results])
             for key in ("vexec_unbumped", "vexec_unbumped_commit", "vexec_unbumped_1d")}
    boot = boots["vexec_unbumped"]
    headline = {"versioned_exec_updates": n, "no_bump_in_release": k, "share": k / n if n else None,
                "ci95": [lo, hi], "ci95_repo_bootstrap": boot, "repos": len(results),
                "plugins": total.get("plugins", 0),
                "plugins_with_versioned_exec_update": total.get("plugins_vexec", 0),
                "no_bump_in_commit": total.get("vexec_unbumped_commit", 0),
                "no_bump_within_24h": total.get("vexec_unbumped_1d", 0),
                "ci95_repo_bootstrap_commit": boots["vexec_unbumped_commit"],
                "ci95_repo_bootstrap_24h": boots["vexec_unbumped_1d"],
                "unversioned_exec_updates": total.get("uexec", 0),
                "updates_from": _date(first), "updates_to": _date(last)}
    if as_json:
        for r in results:  # per plugin: the update count and the exec changes, not every event
            r["plugins"] = [{"root": p["root"], "name": p["name"],
                             "updates": sum(u["content"] for u in p["updates"]),
                             "exec": [u for u in p["updates"] if u["kinds"]]} for p in r["plugins"]]
        print(json.dumps({"headline": headline, "total": total, "repos": results, "errors": errors}, indent=1))
    elif as_csv:
        w = csv.DictWriter(sys.stdout, fieldnames=CSV_COLS, lineterminator="\n")
        w.writeheader()
        for r in results:
            w.writerow(_row(_name(r), r, r["summary"]))
        tot = {"updates_from": first, "updates_to": last, "commits": sum(r["commits"] for r in results),
               "external_entries": sum(r["external_entries"] for r in results)}
        w.writerow(_row("TOTAL", tot, total))
    else:
        print(report(results, errors, total))
        if boot:
            b1, b2 = boots["vexec_unbumped_commit"], boots["vexec_unbumped_1d"]
            print(f"    repo-bootstrap 95% CI (resamples whole repos): {100 * boot[0]:.1f}-{100 * boot[1]:.1f}%; "
                  f"same commit {100 * b1[0]:.1f}-{100 * b1[1]:.1f}%; 24h {100 * b2[0]:.1f}-{100 * b2[1]:.1f}%")
    return 0 if results else 1
