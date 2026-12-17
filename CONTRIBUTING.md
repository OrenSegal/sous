# Contributing

Bypasses are security bugs: report them privately (see [SECURITY.md](SECURITY.md)), not in an issue or PR.

## Red first

Every behavior change starts as a test that fails:

- **A new bypass** gets a `check 2 '<command>'` row in `tests/adversarial.test.sh`. Run the suite and see it fail, then fix `hooks/sous-guard.sh`.
- **A new guard rule** gets a row in `tests/rules.test.sh` (a command it blocks, a near-miss it allows); that suite fails if a guard message has no row.
- **A false positive** gets a `check 0 '<command>'` row the same way.
- **A known gap** the guard can't close stays a `check 0` row under `KNOWN_GAP`, and SECURITY.md lists it.
- **A `sous` change** gets a case in `tests/install.test.sh` (`gate.test.sh` / `fleet.test.sh` for those commands) that fails against the old `bin/sous`. A new gate check is one `@gate_check` function in `bin/sous` plus its cases in `tests/gate.test.sh`. New features with no need for sous's settings helpers go in `lib/sous_<name>.py` as pure functions with a case in `tests/lib.test.sh`; `bin/sous` keeps only the glue.

A test that passes before the fix doesn't prove the fix.

A fact quoted in several files (versions, the demo capture, this list of suites, `sous --help`) is checked by `lib/sous_drift.py`. Run `python3 lib/sous_drift.py --fix` before you push; it fixes what a machine can and names the rest. On a pull request from this repo, the drift-fix workflow does the same and commits the fix to your branch.

## Run everything

```bash
python3 lib/sous_drift.py         # under a second; --fix fixes what a machine can
bash tests/sous-guard.test.sh
bash tests/adversarial.test.sh
bash tests/rules.test.sh          # every guard rule has a block and an allow fixture
bash tests/tests-ran.test.sh
bash tests/tests-weakened.test.sh
bash tests/install.test.sh        # about 2 minutes; temp HOME, no network
bash tests/lib.test.sh            # pure lib/ modules, no HOME
bash tests/ssot.test.sh           # guard and Python agree: versions, log path, log row shape
bash tests/gate.test.sh           # throwaway repos and worktrees; temp HOME
bash tests/fleet.test.sh
bash tests/agent-guard.test.sh    # Agent model deny list
bash tests/cli-hardening.test.sh
shellcheck -S warning hooks/*.sh bin/tests-ran bin/tests-weakened docs/demo.sh tests/*.sh
ruff check bin/sous lib           # settings in ruff.toml
claude plugin validate . --strict
claude plugin eval . --scaffold --allow-tools Bash --runs 3   # optional: real sessions with a no-plugin baseline, costs money; CI only builds the scaffolds
```

The plugins under `plugins/` keep their own suites and their own CONTRIBUTING.md; run them from the plugin's folder (CI's `plugins` job does the same):

```bash
(cd plugins/cited && python3 -m pytest tests)
(cd plugins/deuce && python3 -m pytest tests)
(cd plugins/scoped && npm ci && npm test)
(cd plugins/architecture-lint && ./tests/run.sh)
```

On macOS, also run the table suites under `/bin/bash` (3.2). The guard
must work there, so avoid bash 4+ features such as `${var,,}`, `mapfile` and
associative arrays. CI runs bash 5 on Linux and 3.2 on macOS.

## Running in a sandbox

Every knob that lets the suites run where ports, the network or the uv cache are blocked:

| Variable | Effect |
|----------|--------|
| `SOUS_TEST_OFFLINE=1` | `tests/install.test.sh` skips the unreachable-host row (needs a real resolver) |
| `SCOPED_OFFLINE=1` | `plugins/scoped` skips the npm-registry launcher test |
| `SOUS_LOCK_WAIT=<s>` | how long install/uninstall wait for the project lock (default 10) |
| `SOUS_AGENT_DENY_MODELS=""` | turns the Agent model guard off |
| `SCOPED_MAX_SKIPS=<n>` | fails the scoped run above n skipped tests (set it in CI) |

cited and deuce tests start local servers and need `sandbox.network.allowLocalBinding: true`; pytest needs a writable `UV_CACHE_DIR`/`TMPDIR`. A command the sandbox blocks retries outside it unless you install with `--strict`.

## Rules

- Tests never touch the real `~/.claude` or the network. Use the temp `HOME` helpers in `tests/install.test.sh`, and a local git remote for marketplace checks.
- `install` and `upgrade` stay additive. Anything they add goes through `merge()`, so the manifest records it and `uninstall` can reverse it.
- The guard never logs command text, only a timestamp and a reason.
- If you change a guard message, regenerate the demo with `bash docs/demo.sh > docs/demo.txt` and paste it into the README block; `tests/install.test.sh` fails until both match.
- The version lives only in `.claude-plugin/plugin.json`. Add a line under that version in CHANGELOG.md; the release workflow publishes that section when the tag is pushed.
