# CLAUDE.md

Rules for an agent that works in this repository. CONTRIBUTING.md gives the rules for tests, the guard and the docs. Obey it too.

## Gates

CI (`.github/workflows/ci.yml`) runs these commands. `.brigade/config.yaml` holds the same commands, one stack per line. Change gate commands there and here together.

Run all gates before each commit and push. Do not merge while CI is red or running.

```bash
# setup
python3 -m pip install -q pytest==9.2.0
(cd plugins/cited && python -m pip install -r requirements-dev.txt)
(cd plugins/deuce && python -m pip install -r requirements-dev.txt)
(cd plugins/scoped && npm ci)
# fast (static checks)
shellcheck -S warning hooks/*.sh bin/tests-ran bin/tests-weakened docs/demo.sh tests/*.sh evals/*/setup.sh
uvx ruff@0.17.4 check bin/sous lib
python3 -m py_compile bin/sous lib/*.py
python3 bin/sous marketplace-check --offline
for t in . .claude-plugin/plugin.json .claude-plugin/marketplace.json commands agents skills mods/handoff plugins/*/; do npx -y @anthropic-ai/claude-code@2.1.322 plugin validate "$t" --strict; done
(cd plugins/cited && uvx ruff@0.17.5 check . && shellcheck bin/cited)
(cd plugins/deuce && uvx ruff@0.17.5 check . && shellcheck bin/deuce evals/*/setup.sh)
(cd plugins/architecture-lint && shellcheck architecture-lint.sh tests/run.sh)
(cd plugins/brigade && shellcheck tests/run.sh)
# verify (tests): each tests/*.test.sh, as listed in CONTRIBUTING.md "Run everything", then
npx -y @anthropic-ai/claude-code@2.1.322 plugin test mods/handoff
npx -y @anthropic-ai/claude-code@2.1.322 plugin test plugins/blast-shield
(cd plugins/cited && python -m pytest tests -v)
(cd plugins/deuce && python -m pytest tests -v)
(cd plugins/scoped && npm test)
(cd plugins/blast-shield && node test/verify.mjs)
(cd plugins/architecture-lint && ./tests/run.sh)
(cd plugins/brigade && ./tests/run.sh)
```

- `.claude/hooks/fast-gates.sh` runs each `fast` of `.brigade/config.yaml` before `git commit` and `git push`. It blocks the call when a gate fails. It does not run `verify`. Run the tests yourself.
- `hooks/fast-gates.sh` is the source of that hook. Edit it there, then copy it to `.claude/hooks/`. `tests/fast-gates.test.sh` tests it.
- Keep this file in `.claude/`. The repo root is the plugin root, and `plugin validate --strict` fails on a `CLAUDE.md` there ("not loaded as project context").
- Use Claude Code 2.1.322 for `plugin validate`, as CI does. Claude Code 2.1.337 warns on the `bin/` folder, and `--strict` then fails.

Reasons, from the last 100 CI runs and the 59 merged PRs among the last 67 closed (measured 2026-12-05 with `gh api`):

- Type check: 4 of 12 failed runs were TypeScript errors in `mods/handoff` that `claude plugin validate --strict` reports (step "validate plugin"). The fast gates find them: all `fast` commands took 18 s here.
- macOS: 7 of 12 failed runs failed only on macOS (6 in the red-team corpus, 1 timing check in `tests/install.test.sh`). The hook runs on the local bash only. CONTRIBUTING.md tells you how to run the suites under `/bin/bash` 3.2.
- Lint: 1 of 12 failed runs had a shellcheck error.
- Merges: PRs #50, #51 and #52 merged with a failing check. 18 more PRs merged while a check still ran. PR #54 fixed the handoff types that #52 merged red.

## Numbers in documents

Each number in a doc, CHANGELOG or commit message must come from a file or a command run in the session. Put the command next to the number, as the README proof lines do. PR #57 corrected a red-team count in the README.
