"""Behavior checks for brigade's scripts. Run by tests/run.sh."""
import json, os, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = os.path.join(ROOT, "skills", "compound", "scripts", "packs-resolve.py")
STATE = os.path.join(ROOT, "skills", "retro", "scripts", "retro-state.py")


def run(script, cwd, *args, env=None):
    return subprocess.run([sys.executable, script, *args], cwd=cwd, capture_output=True, text=True,
                          env={**os.environ, **(env or {})})


def repo(tmp):
    subprocess.run(["git", "init", "-q", tmp], check=True)
    subprocess.run(["git", "-C", tmp, "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-q",
                    "--allow-empty", "-m", "i"], check=True)
    return tmp


class Packs(unittest.TestCase):
    def resolve(self, source, ref="main"):
        with tempfile.TemporaryDirectory() as tmp:
            repo(tmp)
            os.mkdir(os.path.join(tmp, ".brigade"))
            with open(os.path.join(tmp, ".brigade", "config.yaml"), "w") as fh:
                fh.write(f"packs:\n  - source: {source}\n    ref: {ref}\n")
            return json.loads(run(PACKS, tmp, env={"CE_PACKS_CACHE_ROOT": tmp + "/c"}).stdout)

    def test_plaintext_and_local_schemes_refused(self):
        for src in ("http://example.invalid/o/r", "git://example.invalid/o/r", "file:///etc"):
            out = self.resolve(src)
            self.assertTrue(any("https" in e for e in out["errors"]), (src, out))
            self.assertEqual(out["roots"], [])

    def test_branch_ref_warns_unpinned(self):
        out = self.resolve("https://127.0.0.1:9/o/r", ref="main")
        self.assertTrue(any("not pinned" in w for w in out["warnings"]), out)


class Retro(unittest.TestCase):
    def test_store_ignores_itself(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo(tmp)
            out = json.loads(run(STATE, tmp, "store").stdout)
            self.assertTrue(out["gitignored"], out)
            os.makedirs(os.path.join(tmp, ".context/brigade/retro/extracts"), exist_ok=True)
            with open(os.path.join(tmp, ".context/brigade/retro/extracts/t.txt"), "w") as fh:
                fh.write("x")
            status = subprocess.run(["git", "-C", tmp, "status", "--porcelain"], capture_output=True, text=True).stdout
            self.assertEqual(status.strip(), "")

    def test_single_session_history_copy(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "scripts", "session-history", "extract-skeleton.py")))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "skills", "compound", "scripts", "session-history")))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "skills", "retro", "scripts", "session-history")))


if __name__ == "__main__":
    unittest.main()
