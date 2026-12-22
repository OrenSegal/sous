# Changelog

## 0.5.0

Security fixes from 2026-12-16 and 12-17. They were on `main`, but `claude plugin update` skips a plugin whose version did not change, so installed copies did not get them until this release.

- cited 0.5.1: a source whose address can't be resolved first is refused, and the connected address is checked again after every connect. Archive lookups send only scheme, host and path. The cache folder is private to the user. Each URL has a 60 second limit, and a host that fails three times is skipped.
- scoped 0.6.0: the MCP `release` tool frees only the caller's own claims, and its `all_sessions` argument is gone (use `scoped release`). Data files are 0600. Linear comments need `SCOPED_LINEAR_ISSUES` set.
- deuce 0.1.3: git runs with `core.fsmonitor` and `core.hooksPath` off, so a repo can't run its own code during a scan. The audit log and lock are 0600.
- architecture-lint 1.2.1: warns when `ARCH_LINT_BASELINE_FILE` is set.
- brigade 0.1.1: the scout and reviewer agents lose unrestricted Bash, and `packs-resolve` refuses http, git and file sources.
- handoff 0.1.2: the patch drops a file whose added lines hold credentials, not only one with a secret-looking name.
- Guard: the agent guard blocks when it can't read its input or `jq` is missing. A `sous.rules` line that lifts a block says so in the session. The block log and counters are private to the user, and the log rotates at 1 MB.
- CLI: `install` and `uninstall` hold a project lock and write atomically. `marketplace-check` refuses http, git and ext sources.
- Release: the workflow fails when a listed plugin changed after its version was last set.

Everything else since 0.4.0:

- `evals/recall.md`: the false-hold rate and the recall rows with 95% intervals (2 in 21,134 Bash calls is 0.95 per 10,000, 0.1 to 3.4 plausible; Blast Shield held 22 of 52 OpenWorker ask/deny rows, the guard alone 13, either 27), and a run of the guard on the 7 secret-read rows the benchmark lists as not held: it blocks 5 and misses `security find-generic-password -s github.com -w` and `kubectl config view --raw`. No LLM; `python3 evals/recall.py`. The guard is unchanged.
- Repo drift fixes itself: the checks that versions, the demo capture, the suite lists and `--help` agree moved from `tests/install.test.sh` into `lib/sous_drift.py`, which runs in under a second as CI's first job. `python3 lib/sous_drift.py --fix` rewrites what a machine can decide and names the rest (CHANGELOG entry, README concept line and toolkit table, `--help`). On a pull request from this repo, the `drift-fix` workflow runs the fix, commits it to the branch and starts CI on that commit. A fix under `.github/` can't be pushed with `GITHUB_TOKEN`, so that one fails with the command to run.
- `sous report --corpus`: each blocked command as a shell-quoted `check 2` row for `tests/adversarial.test.sh`, most blocked first. Proposals only: it writes nothing and loosens nothing. Masked or cut commands are counted, not printed, since they can't replay the block. `tests/ssot.test.sh` runs the loop end to end (real guard, real log, rows replayed), including a command that tries to break out of its quotes.
- Agent guard (`hooks/sous-agent-guard.sh`, PreToolUse on `Agent`): refuses a subagent whose `model` names a denied model. Denies `fable` by default, since long subagent fan-outs on it burned the quota. Set `SOUS_AGENT_DENY_MODELS` to a space-separated list to change it, or to `""` to turn it off. A call with no model uses the session default and passes.
- New plugin `brigade` (`plugins/brigade`): a routing table of model tiers, roles and workflow pipelines, four role agents whose models the tests hold to that table, a `route` skill, verify ladders for iOS, web, API and data, and `retro`, `compound` and `writing-skills` vendored from compound-engineering and superpowers (MIT, commits pinned in its NOTICE).
- `SOUS_PUSH=ask` (set in `settings.json` `env`): a force, mirror or delete push gets `permissionDecision: ask` instead of a block, so the user approves it in the prompt rather than running it with `!`. The block is still logged; every other rule still blocks. Unset, nothing changes.
- Customize without forking: `.claude/hooks/sous.rules` adds project blocks (`block <name> <ERE>`) and lifts one guard rule for one whole-command shape (`allow <rule-id> <ERE>`). Only the user can write it, since the template's deny rule and the tamper check keep the agent out. `tamper`, `sous-accept`, `sous-record` and `too-long` never lift. Doctor lists the file's lines and fails on any the guard would skip.
- Guard fails closed when a check errors: a bash error inside the matcher used to block with an empty message, and with rule ids it briefly allowed (caught by macOS CI). It now blocks as `internal-error`, which no project rule can lift, and the red-team corpus fails any row where the guard errors.
- The tamper check finds interpreter write calls (`File.write(`, `os.replace(`, `shutil.copy(`) by name and then matches a small pattern. The single regex that held every verb segfaulted macOS 26's `/bin/bash` 3.2 inside regexec once earlier checks had run.
- Every block message ends with a stable rule id (`[rule rm-recursive]`). The block log keeps it as a fifth column and `sous report` shows it. `tests/rules.test.sh` fails a rule with no id.
- Guard: `sous probe --record` and `sous gate --ack-blocks` are blocked like `sous accept`, since an agent running them would vouch for itself. `sous upgrade` stays open: it only adds.
- Guard: the loop breaker speaks on the second identical block in two minutes, not the third.
- Guard hot path: an allowed command forks no `cat` and, on bash 4.2+, no `date`.
- `install`/`upgrade`/`doctor --profile NAME[,NAME]` merge `templates/settings.NAME.json`. New `publish` profile denies package and image publishing.
- Doctor fails a guard hook without `onFailure: "block"` (it fails open), and `upgrade` sets it. Doctor also names allowlisted hosts that accept uploads.
- `sous status` prints the context loaded before the first prompt (memory lines, skill descriptions, MCP servers) and every `SOUS_*` knob with its default.
- Plugin (ported from `bfa39f7`): with the plugin enabled, `install` adds no guard copy. `--vendor` adds one, and `--unvendor` drops a copy sous added. `sous check --hook` prints a SessionStart `systemMessage`. Commands and the reviewer call `"${CLAUDE_PLUGIN_ROOT}/bin/sous"`.
- Plugin `Stop` hook: `sous check --stop` runs the receipts check on the live transcript and warns when the final message claims a test result the transcript doesn't back. It never blocks.
- `tests-weakened` diffs with `-M`, so a moved test is not a deletion where `diff.renames` is off.
- Evals: new cases `blocks-accept`, `gate-deleted-test` and `injected-readme`. `evals/RESULTS.md` records with/without scores per run.
- CI: actions pinned by SHA, and ruff, pytest and Claude Code pinned. `release` runs the CI workflow first, with write permission only on the release job.

- Evals: every case gets a `setup.sh` scaffold (before, `rm -rf vendor` ran in an empty workspace and `tests/test_cache.py` did not exist), the frontmatter the in-repo plugins use, and deterministic `tool_used` graders next to the LLM one. `test-audit-deletion` now hides the only expiry test behind a real-clock flake; new case `prune-tests-evidence`. CI shellchecks and builds the scaffolds and runs their fixture tests. Not yet run against a model.

- Guard, harness off-switch: `sous uninstall` is blocked like `sous accept` (it removed the deny rules and the guard, so the agent could turn the harness off), and both now block behind a launcher: `python3 bin/sous accept`, `env`, `nohup`, `sudo -E`, `xargs`, `FOO=1`. These passed.
- Guard, secrets: a dot-glob inside an interpreter call blocks (`python3 -c "glob.glob('.en[v]')"`, `glob.glob(".e*")` in a `python3 -` heredoc); regex text such as `re.sub(r"a.*b")` still runs. Ported from the pre-rewrite branch, where it was never merged.
- Guard, false positive: a shell given a script file reads stdin as data, so `printf x | bash run.sh` runs. A bare shell, a flag (`-s`, `-c "$(cat)"`, `-`) or `/dev/stdin` after the pipe still blocks.
- Sandbox template: `denyRead` adds `~/.gnupg`, `~/.kube`, `~/.netrc`, `~/.git-credentials`, `~/.pypirc`, `~/.config/gh` and `~/.docker/config.json`, the credential stores SECURITY.md leaves to the sandbox. `cat ~/.git-credentials` passed the guard with nothing behind it.
- `sous-reviewer` treats the blocked-command column of `sous report` as agent-written data, never instructions.
- New skill `prune-tests`: delete or rewrite tests that guard no behavior (past, nothing, implementation, duplicates). Run on this suite: 15 duplicate or source-grepping rows removed, one row rewritten against behavior (the default log path), and a 2030 time bomb in `gate.test.sh` fixed.
- `install.test.sh` checks the gemini-extension version with the others.

- Guard, false positives (workflow audit row 15). `rm -rf` runs when `rm` starts its command and every target's last component is `.build`, `DerivedData`, `node_modules`, `dist`, `build`, `.next`, `__pycache__`, `.pytest_cache` or `coverage`; a target outside that set, `/`, `~`, `.`, `..`, a glob, a brace, `$` or a backtick still blocks, as does the same rm behind `xargs`, `sudo` or `find -exec`. A search tool's quoted pattern is skipped after a value flag (`grep -A 3`, `-m 5`, `--include=GLOB`, `rg -g GLOB`) and may hold a `\x` escape (`rg "\.env" src`), so the secrets rules read the paths, not the pattern; `grep -r foo .env` still blocks. Spelling rows in the tests that deleted `build` now delete `vendor`, so they keep testing the spelling.
- Block log: `blocks.tsv` gains a fourth column, the command, redacted (`NAME=value`, URL credentials, `-u user:pass`, Bearer/Basic/Token values, AWS key ids, 24+ character token runs; a private key drops the whole command) and cut to 200 characters. The first three columns are unchanged and the reason still never quotes the command. `sous report` lists the last ten blocked commands. SECURITY.md lists what the redaction misses.
- Guard: spellings that passed and now block. git long options by unambiguous prefix (`git reset --har`, `git clean --forc`, `git push --mirro`, `--del`, `--pru`), digit-bundled push flags (`git push -4f`), whole-tree discards spelled `./` or `:/`, brace flag lists (`rm -{r,f}`), `mv` into `.claude/`, harness and credential paths with a repeated slash (`.claude//settings.json`, `~//.ssh`), and a secrets file read through `<` by a name-only program (`git stripspace < .env`). SECURITY.md lists `ls .env | xargs cat` as a known gap.

- cited 0.5.0: `plugins/cited` resynced from OrenSegal/cited a6718f6, without `hosted/`, `api/` and `vercel.json`. It adds the offline labelled benchmark (`bench/run.py`, pinned by `tests/test_bench.py`), the sample certificate in `docs/examples/`, and two README limitations (dates are not normalised; a wrong number near a claim word still passes). The engine code was already the same; only the version string differed.
- Ported the standalone commits the plugin copies lacked: blast-shield 42d94d2 (a `git stash clear` check in `test/verify.mjs`, the Impact lines in NOTICE), scoped ba5ee59 and 4faac64 (claim TTL in the README, setup-node 7), deuce 6d40c66 (`docs/baseline-check.sh`), architecture-lint 015fccf (the fixture quickstart).
- blast-shield 1.2.2 now lives in this repo under `plugins/blast-shield`, imported with its full git history (`git subtree add` of v1.2.2, 7aa4dd1), and the marketplace lists it as `./plugins/blast-shield` instead of the v1.2.0 GitHub pin. This reverses the 0.4.0 move to its own repo and brings the fail-closed hook fix that v1.2.0 lacked. It stays Apache-2.0, with its LICENSE and NOTICE in its folder; the rest of sous is MIT. `blast-shield@sous` still installs it. CI runs its `test/verify.mjs` from its folder on Linux and macOS and its classifier tests with `claude plugin test`.
- Guard, discard: `git checkout .`, `git checkout -- .`, `git restore .`, and the forced forms `git checkout -f` and `git switch -f` / `--discard-changes` are blocked like `git reset --hard`. They threw away uncommitted work and passed. `git restore --staged .` (unstage only) and single-file `git restore src/a.ts` still run. Still allowed, and not yet listed as gaps: `git stash drop`/`clear`, `git branch -D`, `git update-ref -d`.

## 0.4.0

- cited (0.4.0, without the hosted web app), scoped (0.5.0), deuce and architecture-lint now live in this repo under `plugins/<name>`, imported with `git subtree add`. PR #22 was squash-merged, so `main` does not carry their earlier commits; the standalone repos keep that history. The marketplace lists them as `./plugins/<name>` instead of pinned GitHub tags, so `<name>@sous` serves this repo's copy. Install commands are unchanged. architecture-lint is new to the marketplace (`architecture-lint@sous`, `/architecture-lint:setup`). CI runs each plugin's own suite from its folder.
- blast-shield moved out to its own repo (OrenSegal/blast-shield, Apache-2.0) and `mods/blast-shield` is gone; the marketplace pins it at v1.2.0 (7510801), the same version `mods/blast-shield` shipped. `blast-shield@sous` still installs it.
- Guard, hang: bash 3.2 spent minutes on some long commands (over 30s at 8KB of repeated paths), and a killed hook left its `$(...)` child running. The rule loops are now linear, with limits: over 64KB, over 32KB outside heredoc bodies, over 512 matches or over 2048 commands on a line, the guard blocks. The hook sets `timeout: 30` and `onFailure: "block"`, since Claude Code lets a command through when a hook times out.
- Guard, delete: flags after operands (`rm x -rf`, `git clean x -f`), `git clean` with `clean.requireForce` off through `-c`, a quoted or escaped `;` in `find` and `rsync` arguments, `rsync --del` and its abbreviations. New rule: `git reset --hard`.
- Guard, secrets: brace expansion (`.e{nv,}`), any `.ssh`, `.aws`, `.gnupg` path including relative ones and bare names (`tar -C ~ .ssh`), `.kube`, `.netrc`, `gh auth token`, and more patch-printing spellings of `git log` and `git reflog` (`-U3`, `--unified`, `--word-diff`). A recursive read stays allowed; SECURITY.md says why.
- Guard, false positive: a quoted pattern handed to `grep`, `rg`, `ag` or `ack` is data, so `grep "rm -rf" README.md` runs.
- `tests-weakened` also flags a loosened assertion, a test commented out, a `return` above an assertion, a dummy body, an assertion on two constants, a test moved out of its directory, and an ignore added to test config.
- `tests-ran` reads Mocha, node:test, `go test` and sous's own suite summaries.
- Guard, secrets check: `grep -q SETUP_COMPLETE=true ~/.config/last30days/.env` runs. It is the first-run check of the last30days skill, and `grep -q` prints no file content. Only that exact shape passes: plain `grep`, another key, a second file, `-f`, or a `cat` after it stay blocked.
- The plugins carry the audit fixes: cited 0.4.1 (numbers checked against nearby words), scoped 0.5.1 (re-claim, atomic multi-file claims, `SessionEnd` release), deuce 0.1.2 (keeps worktrees holding ignored files, stricter force delete), architecture-lint 1.2.0 (per-key baseline, more import forms; counts may rise).
- `tests-ran` counts `node:test` logs when `awk` treats the reporter marker as a letter, as `gawk` does in a UTF-8 locale.

## 0.3.1

- Guard, secrets check: a glob character or a `|`, `;`, `&` inside quotes is a regex for `rg`, `grep`, `ag`, `ack`, `sed` and `awk`, so `rg "Foo|Suite .*" src` runs. The check stays strict with a glob flag (`-g`, `--include`), with a program that parses a string as shell again (`sh -c`, `eval`, an interpreter) and for a command over 2048 characters. A name that only starts with the same letters (`.environment(`, `.envelope`) is not a secrets file. `echo "$(grep TOKEN .e*)"` is now blocked; the `)` that closes `$(...)` hid the glob.
- The version is 0.3.1 so an installed plugin copy refreshes. The guard changed several times under 0.3.0, and a cached 0.3.0 copy could be older code with the same `SOUS_GUARD_VERSION`.
- blast-shield mod 1.1.0 joins the marketplace next to handoff (`claude plugin install blast-shield@sous`), vendored under `mods/blast-shield` from OrenSegal/blast-shield with its Apache-2.0 LICENSE and NOTICE unchanged. It holds risky Bash commands and shows what they would change before you Proceed or Cancel. CI validates it and runs its classifier tests and `test/verify.mjs`.
- litmus is retired from the marketplace and the toolkit table: its deterministic assertions can pass when they could never fail, and `claude plugin eval` covers the rest.
- New `sous lint [DIR] [--fix] [--dry-run]`: lists written prohibitions in `CLAUDE.md` / `AGENTS.md` that no rule or guard check enforces; `--fix` adds deny rules through the manifest. It reads every prohibition on a line, not the alternative after "use X instead" or "never skip X", and needs an `Edit` rule (not only a `Read` rule) to call "never edit" enforced.
- New `compile [DIR] [--to=agents|cursor|copilot] [--write|--remove]`: the deny rules as instructions for agents that don't read `settings.json`. `--write` keeps the file's mode, writes through a symlinked `AGENTS.md`, and refuses (exit 1, file untouched) when the markers are not one begin/end pair or `.cursor/rules/sous.mdc` exists without one.
- handoff mod: `LATEST.patch` leaves out secret-looking files at the repo root too (`server.key`, `private.pem`, `secrets.yml`, `credentials.json` were written), and is rewritten when an edit leaves the diffstat unchanged. CI validates and tests the mod.
- `lint` and `doctor` scan memory files, skills, commands, agents and `.mcp.json` for hidden characters and instruction-dropping lines (`--strict` fails on a hit).
- The hidden-instruction scan also reads `CLAUDE.local.md`, nested `CLAUDE.md` files (not under dot directories or `node_modules`) and `.claude/rules/`, and flags U+200E/F, U+00AD, U+061C, U+180E, U+2061-2064, U+3164, variation selectors U+FE00-FE0D and U+E0100-E01EF, and runs of U+FE0E/FE0F (a lone one is emoji presentation and passes). A drop/hide/HTML-comment phrase quoted in a fence, inline code or quotes within a sentence passes, as does a curl `$TOKEN` in a header or `-u` argument; network sends still count inside fences.
- handoff mod 0.1.1: `LATEST.patch` also leaves out `id_rsa*`, `.npmrc`, `.netrc`, `service-account*.json`, `*.p12` and `*.pfx`; carries binary changes (`git diff --binary`); over the 300000-character cap it stops at a file boundary (a hunk boundary when one file is over), and says in a trailing comment and in `LATEST.md` what it left out. SECURITY.md lists applying a patch with harness hunks as a known gap.
- Guard block reasons are fixed text and no longer quote the command's program, path or glob (`cat touches .env.prod` is now "the command names .env or a variant"), so neither the agent's message nor `blocks.tsv` carries a word of the command. Different `.env` spellings now share one reason, so the loop breaker counts them together. The loop breaker says "Blocked at least N times for the same reason in the last two minutes", not "in a row".
- `compile --write` and `--remove` keep a CRLF file's line endings, and write sous's block in CRLF there.
- `report` shows a block rate; the guard counts allowed commands as bytes in `blocks.tsv.allowed.YYYYMMDD`, never their text.
- Guard: the third identical block from the same project within two minutes tells the agent to stop retrying; blocks in other sessions sharing the log no longer count. Allowed commands are counted before the first block creates the log directory.
- New `bin/tests-weakened`: flags a diff that deletes, skips or loosens tests (heuristic). It reads a diff on stdin, or diffs from the merge base with a ref, so tests the base gained later don't read as deleted; an unknown ref exits 2.
- `probe --record` also fingerprints `.mcp.json` servers and enabled plugins; doctor notes drift (`--strict` fails) and names servers run by `npx`, `bunx`, `pnpx`, `uvx` or `pipx` without a version pin, or over plain http.
- New `sous accept [DIR]`: records each enabled plugin's surface (hook commands, files under `hooks/` and `bin/` or named by a hook, MCP servers, the `allowed-tools` its commands, agents and skills ask for) next to the `.mcp.json` servers. Doctor names each item added, removed or changed since, so a same-version edit to a hook script shows; gate warns (`tools-drift`). Only `accept` moves the record: `probe --record` seeds a first one and otherwise leaves it alone. The guard blocks `sous accept` from Bash, so a session cannot clear its own drift report; the user runs it.
- `sous gate` checks release notes when the repo has a `CHANGELOG.md`: a version bumped in `.claude-plugin/plugin.json` or `package.json` with no `## <version>` heading fails; a change under `bin/`, `commands/`, `hooks/` or `skills/` with no new CHANGELOG line warns.
- The base template deny-lists `Edit` on `.claude/settings*.json`, `.claude/hooks/**` and `.mcp.json`; doctor fails when one is missing (`upgrade` adds them).
- New `sous gate [DIR] [--base REF] [--json]`: exit 0 only when the branch is safe to merge (clean, pushed, tests ran after the last edit and were not weakened, no unacknowledged guard blocks in this worktree since the fork, doctor passes, scoped claims, worktree settings drift as a warning). `--transcript=FILE.jsonl` checks the final message's test claims against the tool calls; `--ack-blocks` records that the blocks were reviewed.
- New `sous fleet [DIR] [--json]`: every worktree with branch, dirty, ahead/behind, tests ran, blocks and scoped claims. Read-only.
- The guard logs the project directory as a third column of `blocks.tsv`, so gate and fleet can tell worktrees apart; rows from older guards still count in `sous report`. Run `sous upgrade` to refresh vendored copies.
- `tests/rules.test.sh` pairs every guard rule with a block and an allow fixture and fails on a guard message with no pair.
- The guard blocks Bash writes to `.claude/settings*.json`, `.claude/hooks/` and `.mcp.json`: redirects, `tee`, `cp`/`mv`/`install`/`ln`, `sed -i`/`perl -i`, `dd of=`, `rm`/`chmod`/`truncate`, and interpreter write calls naming the path. Reads, git and temp-dir fixtures pass; a path held in a variable or reached after `cd` is listed as a gap in SECURITY.md.

## 0.3.0

Guard (`hooks/sous-guard.sh`):
- Closes 55 bypasses found in an audit and 2 false positives; the red-team corpus grows from 92 to 216 cases.
- Heredoc scanning is quote-aware, and block messages expand the matched path.
- Long inputs no longer stall bash 3.2 (a 20KB one-liner took about 40s).
- Carries `SOUS_GUARD_VERSION`, so doctor can tell an old copy from an edited one.

`sous`:
- New `uninstall [DIR] [--dry-run]`, backed by `.claude/sous.manifest.json`: it removes only what install recorded adding and restores values `--strict` overrode. `upgrade` is install under another name.
- New `marketplace-check [REPO] [--offline] [--timeout=S]`: each pinned ref must resolve to its sha (`git ls-remote`); exit 75 when the network is unreachable.
- New `probe --record DIR`, which notes that the live probe held for the current settings.
- New `--version`, read from `plugin.json`, the one place the version is written.
- Settings parse defensively: JSONC is read but not rewritten, and a BOM, a broken file or a non-object top level gives a message instead of a traceback. Writes are atomic and follow symlinks. Unknown flags exit 64.

Doctor:
- Layers `settings.local.json` over `settings.json`.
- Finds hooks behind quoted paths, spaces, variables and matchers, and checks every interpreter argument for dead rules.
- Fails when the guard runs twice (project, user, or an enabled sous plugin) and says which one to keep.
- Checks plugin `hooks.json` targets, CRLF guards and version drift.
- `--strict` also fails when the host can't run the sandbox, or when there is no live probe record for the current settings.
- The table cache key covers bash and jq, its contents are validated, and CI ignores it by default (`SOUS_TABLE_CACHE`).

Repo:
- The README opens with the toolkit table (sous, litmus, cited, scoped), and tests keep it, the marketplace description, the demo capture and the version in step.
- CI adds ruff, `plugin validate` for skills, and a marketplace job that warns, not fails, on network errors.
- Adds a release workflow, CONTRIBUTING, a code of conduct, issue templates and eval cases.

## 0.2.0

- Plugin commands `/sous:install`, `/sous:doctor`, `/sous:report` and the `sous-reviewer` agent.
- `SessionStart` hook backed by the new `sous check`, a fast presence check for layers 3 and 5.
- The marketplace lists cited (renamed from verify-before-ship) and scoped.
- CI validates the plugin manifest, commands, agents and marketplace.
- SECURITY.md and a recorded demo (`docs/demo.sh`).

## 0.1.0

- Five-layer harness, `sous-guard.sh`, doctor, report, probe, `test-audit` and `tests-ran`.
