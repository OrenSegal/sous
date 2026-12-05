# sous

sous: runtime guardrails and merge gates for autonomous coding agents, with Claude Code as the reference runtime.

[![ci](https://github.com/OrenSegal/sous/actions/workflows/ci.yml/badge.svg)](https://github.com/OrenSegal/sous/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)

For anyone who lets a coding agent run Bash in a repo they care about. See what it
would change in a project, without changing it:

```bash
git clone https://github.com/OrenSegal/sous ~/.sous
~/.sous/bin/sous install /path/to/project --dry-run
```

![The sous guard blocking rm -rf, a force push and a .env read, and letting git status through](docs/demo.svg)

The capture above is the real output of `bash docs/demo.sh`, rendered by
`python3 docs/demo_svg.py`; `tests/install.test.sh` fails if either drifts.

| Threat | Control | Proof (run it) |
|---|---|---|
| Destructive command (`rm -rf`, force push, `git reset --hard`, `git clean`, `rsync --delete`) | `sous-guard.sh` PreToolUse hook, plus the deny rules `sous install` writes | 9 of the guard's 19 rules, each with a block and an allow fixture (`bash tests/rules.test.sh` prints `19 rules, 79 passed`: three checks per rule (block, allow, rule id) plus one per guard message); red-team corpus (`bash tests/adversarial.test.sh` prints `554 passed`: 338 spellings it must block, 188 it must let through, 28 timing, log, loop-breaker and project-rule checks) |
| Secret read (`.env`, `~/.ssh`, globs like `cat .e*`, `gh auth token`) | the same hook, `.env` deny rules, and the OS sandbox's `denyRead` | 4 of the 19 rules, a block and an allow fixture each (`tests/rules.test.sh`); the secrets sections of the same corpus |
| Fake-green tests (the run passed but executed nothing) | `tests-ran`, and `sous gate --test-log` | 53 test-log cases (`bash tests/tests-ran.test.sh`) |
| Weakened tests (deleted, skipped, loosened assertion, early `return`) | `tests-weakened`, and `sous gate` | 56 cases (`bash tests/tests-weakened.test.sh`) |
| Plugin drift (a plugin changes a hook script without bumping its version) | `sous accept` records each plugin's surface; `sous doctor` and `sous gate` name what changed | 16 drift checks in `tests/install.test.sh` |
| Concurrent edits between sessions | `scoped`: file claims enforced by a PreToolUse hook | 8 OS processes race `claim()` on one SQLite file and exactly one wins, every round (`plugins/scoped/test/concurrency.test.mjs`); 6 racing hook processes, 1 allowed and 5 denied (`test/hook.test.mjs`); `npm test` in `plugins/scoped`: 109 pass, 1 skipped |
| Lost work on cleanup (squash-merged branch, dirty worktree, unpushed commits) | `deuce`: dry run first, refuses unsafe removals, audit log and undo; guard rules on `git checkout -- .` and `git reset --hard` | 105 cases (`python3 -m pytest tests` in `plugins/deuce`) |

The guard runs on every Bash call, so `sous doctor` fails when the best of
three benign calls takes over 500ms (`SOUS_GUARD_MS`), and prints the time when
it passes. Five runs of `sous doctor /path/to/project | grep 'guard answers'`
on the author's M2 laptop on 2026-11-07 printed 23 to 33ms. Five runs on
2026-11-05, same guard, printed 108 to 338ms; why they were slower was not
recorded.

## Components

```mermaid
flowchart LR
  CC["Claude Code session"] -->|"every Bash call"| G["hooks/sous-guard.sh (PreToolUse)"]
  G -->|"reason + redacted command"| LOG["~/.claude/sous/blocks.tsv"]
  CLI["bin/sous: install, doctor, gate, fleet, lint, compile, accept"] --> LIB["lib/sous_*.py"]
  CLI -->|"writes from templates/"| SET[".claude/settings.json: deny, ask, sandbox"]
  SET --> CC
  CLI -->|"report, gate"| LOG
  CLI -->|"gate"| TR["bin/tests-ran"]
  CLI -->|"gate"| TW["bin/tests-weakened"]
  MKT[".claude-plugin/marketplace.json"] --> PL["plugins/: blast-shield, scoped, deuce, architecture-lint, brigade"]
  MKT -->|"github source, pinned sha"| CITED["OrenSegal/cited"]
```

Why it is built this way, with the alternatives that were rejected:
[docs/decisions.md](docs/decisions.md).

## What runs outside Claude Code

These are plain CLIs that read files, logs and git, so any agent, CI job or
person can run them:

- `deuce` (`plugins/deuce/bin/deuce`; Python 3.10+ and git, standard library only)
- `tests-ran` and `tests-weakened` (`bin/`), and `sous gate`, which checks a
  branch with both before merge
- `sous compile --to=agents|cursor|copilot`, which writes the deny rules into
  `AGENTS.md`, `.cursor/rules/sous.mdc` or `.github/copilot-instructions.md`

Only Claude Code enforces the rest: the guard hook, the deny and ask rules, the
sandbox settings, `scoped` claims and `blast-shield` holds all run inside its
permission and hook system. Other agents read the compiled rules as a request,
not a block.

One marketplace, seven Claude Code plugins, five layers. Each layer catches a
different way an agent's work goes wrong, and each plugin installs on its own:

1. **Block** what should never run. `sous` stops Bash calls that delete,
   force-push or read secrets; `blast-shield` holds risky commands and shows
   what they would change before you let them run.
2. **Verify** what the agent says it did. `sous` catches green test runs that
   ran nothing or went green by weakening tests; `cited` re-fetches every cited
   source and flags claims that are not on the page.
3. **Coordinate** sessions working at once. `scoped` lets concurrent sessions
   claim files, enforced by a hook; `handoff` leaves a resume note and patch
   for the next session.
4. **Clean up** after a merge. `deuce` finds merged branches and worktrees,
   dry-runs the sweep, and removes them on approval, with an audit log and undo.
5. **Enforce architecture.** `architecture-lint` fails CI when the count of
   forbidden imports between modules grows, without a fix-everything PR first.

## The toolkit

| Plugin | What it checks | Install |
|---|---|---|
| [sous](https://github.com/OrenSegal/sous) | Bash calls that delete, force-push or read secrets; green test runs that ran nothing; whether the harness still holds | `claude plugin install sous@sous` |
| [blast-shield](plugins/blast-shield) | A mod that holds risky Bash commands (deletes, force-pushes, `kubectl delete`, `terraform destroy`, SQL wipes), shows what they would change and whether you can undo it, and runs them only on Proceed. Apache-2.0 (not MIT) fork of Anthropic's Blast Radius; its LICENSE and [NOTICE](plugins/blast-shield/NOTICE) stay in its folder | `claude plugin install blast-shield@sous` |
| [cited](https://github.com/OrenSegal/cited) | Cited sources that don't contain the words, numbers or names a claim attributes to them | `claude plugin install cited@sous` |
| [scoped](plugins/scoped) | Concurrent Claude Code sessions editing the same files | `claude plugin install scoped@sous` |
| [handoff](mods/handoff) | A mod that writes a resume note and patch (`.claude/handoff/`) after each turn that changes the tree, so the next session can pick up | `claude plugin install handoff@sous` |
| [deuce](plugins/deuce) | Branches and worktrees left behind after a merge (dry run first, audit log, undo) | `claude plugin install deuce@sous` |
| [architecture-lint](plugins/architecture-lint) | Imports that cross a module boundary your architecture forbids, ratcheted against a baseline count | `claude plugin install architecture-lint@sous` |
| [brigade](plugins/brigade) | Which model does each piece of work, what proves it is done per stack (iOS, web, API, data), and whether each mistake became a test or a rule | `claude plugin install brigade@sous` |

Add the marketplace once with `claude plugin marketplace add OrenSegal/sous`.
Each plugin under `plugins/` has its own README and tests. cited lives in
[OrenSegal/cited](https://github.com/OrenSegal/cited), and its README is its
documentation. The rest of this page documents `sous` itself.

## sous

sous is a Claude Code harness you install in one command. A guard hook blocks
Bash calls that delete, discard work, force-push or read secrets, including the
spellings deny rules miss, and every guard rule has a block test and an allow test
(`tests/rules.test.sh`). `tests-ran` and `tests-weakened` catch green test
runs that ran nothing or went green by deleting, skipping or loosening tests,
and `sous doctor` and `sous gate` re-check that all of it still holds.

Real output from `bash docs/demo.sh`, which feeds each command to the guard:

```text
$ /bin/rm -rf src
BLOCKED (sous): recursive force delete. Name the files, list them first, or ask the user. [rule rm-recursive]
  exit 2

$ git -C . push -f origin main
BLOCKED (sous): force, mirror or delete push. Ask the user; they run it themselves with ! if they want it. [rule push-force]
  exit 2

$ sh -c 'cat .env'
BLOCKED (sous): the command names .env or a variant, a secrets file. Read .env.example for the key names. [rule env-file]
  exit 2

$ git status && ls src
  exit 0
```

Used by: [rootcause](https://github.com/OrenSegal/rootcause) scenarios 008, 023
and 024 are recorded from failed sous CI runs.

## The harness

Agent = model + harness. The model is rented; the harness is yours. sous
packages the harness as five layers, each backed by a file Claude Code
already reads:

| Layer | What holds it | sous adds |
|---|---|---|
| 1 Memory | `CLAUDE.md` / `AGENTS.md` | presence and size check |
| 2 Tools | `.mcp.json`, plugins | servers listed, unpinned ones named; each plugin's hooks, `bin/`, MCP servers and tool requests recorded by `sous accept`, so a change is named |
| 3 Permissions + sandbox | `.claude/settings.json` `permissions` + `sandbox` | deny `.env` read/edit, recursive force delete, force push; OS sandbox on with a network allowlist |
| 4 Hooks | `PreToolUse` | `sous-guard.sh`: hard stops for the spellings deny rules miss (`/bin/rm -rf`, `sh -c`, `git -C . push -f`, `cat .env`) |
| 5 Human gates | `permissions.ask`, user settings | push / commit / PR / unsandboxed retry ask first; bypass mode disabled |

It also ships the [`test-audit`](skills/test-audit/SKILL.md) skill, which gates
new tests on the behavior they prove and makes deletions show evidence, the
[`prune-tests`](skills/prune-tests/SKILL.md) skill, which deletes or rewrites
tests that guard no behavior, and
[`tests-ran`](bin/tests-ran), which exits 1 when a test log shows zero executed
tests, and [`tests-weakened`](bin/tests-weakened), which reads a diff and flags
the edit that made the tests pass: deleted, skipped, loosened (`== 42` to
`is not None`), commented out, cut short by an early `return`, replaced by a
dummy, moved out of the test directory, or ignored in test config. It is a
heuristic that reads a diff, so it misses a weakened helper, a block comment or
`if False:`. `xcodebuild` reports success when a filter matches nothing, and pytest,
Vitest, Jest, Mocha, node:test and `go test` stay green when nothing ran;
`tests-ran --help` lists the formats it reads. It reports the largest count it finds, not a sum, so it
is a zero-detector, not a coverage number.

Runs on macOS and Linux (bash and Python 3); on Windows use WSL.

New to harnesses, or deciding what to install? Read the
[harness guide](docs/harness-guide.md): what is necessary, how to treat mods and
plugins, and the gaps still open.

## What sous claims

Three claims, each one checked by something you can run:

1. **Every guard rule has a block fixture and an allow fixture.**
   `tests/rules.test.sh` pairs each rule with a command it must stop and a
   near-miss it must let through, and fails if a block message in
   `hooks/sous-guard.sh` has no pair. A rule that can't be shown blocking and
   allowing doesn't ship. The wider red-team corpus lives in
   `tests/adversarial.test.sh`.
2. **Every written prohibition maps to a control, or lint names it.**
   `sous lint` reads the "never" and "do not" lines in `CLAUDE.md` and
   `AGENTS.md`, takes the command or path in backticks, and asks the real guard
   and your deny rules whether it is enforced. It lists the rest, and the
   prohibitions with nothing checkable in them. `sous lint --fix` adds the
   missing deny rules through the manifest, so `uninstall` reverses them;
   `--dry-run` shows them first. Fenced code blocks are skipped, and `sous
   doctor` reports the same counts. Research on agent instruction files finds
   few security rules in prose map to a real control; this is the check for that.
3. **The agent can't switch the harness off.** `install` deny-lists `Edit` on
   `.claude/settings.json`, `.claude/settings.local.json`, `.claude/hooks/**`
   and `.mcp.json`. Deny rules hold in every permission mode, and the existing
   bypass-mode check covers the mode that skips `ask`. `sous doctor` fails when
   one is missing. The guard blocks the Bash spellings of the same write:
   redirects, `tee`, `cp`/`mv`/`install`/`ln`, `sed -i`, `perl -i`, `dd of=`,
   `rm`/`chmod`/`truncate`, and interpreter calls such as
   `python -c "open('.claude/settings.json','w')"`. A path held in a variable
   or reached after `cd` is a known gap ([SECURITY.md](SECURITY.md)); the OS
   sandbox's write scope is the boundary there.

Around those claims:

- **Loop breaker.** The second identical block from the same project within two
  minutes adds "Stop retrying this; ask the user" to what the agent sees. It counts
  by the log's reason column.
- **Block rate.** The guard counts allowed commands as one byte per day in
  `blocks.tsv.allowed.YYYYMMDD`, never their text, and `sous report` shows
  "N blocks, M allowed (x% blocked)". It is a block rate, not a false-positive
  rate: you still judge each reason by hand.
- **Hidden-instruction scan.** `sous lint` and `sous doctor` flag invisible
  characters (zero-width, bidi controls, soft hyphen, tag characters, runs of
  variation selectors) and lines that tell the agent to drop its instructions,
  hide something from the user or send a secret out, in memory files
  (`CLAUDE.md`, `CLAUDE.local.md`, nested `CLAUDE.md`, `AGENTS.md`),
  `.claude/rules/`, skills, commands, agents and `.mcp.json`. A phrase quoted in
  a code fence, inline code or quotes inside a sentence is a mention and passes;
  a `$TOKEN` in a curl header or `-u` argument passes. Patterns are a short
  list, so a clean scan is not proof. `--strict` fails on a hit.
- **Spend.** Claude Code has no settings key for a budget, so `doctor --strict`
  reminds you to cap an unattended run with `claude -p --max-budget-usd N`.
- **Other agents.** `sous compile --to=agents|cursor|copilot` writes the deny
  rules as plain instructions (`AGENTS.md`, `.cursor/rules/sous.mdc`,
  `.github/copilot-instructions.md`), printing by default and writing a marked
  block with `--write`; `--remove` takes it out. Those agents read it as a
  request. Only Claude Code enforces the rules.

A change to the tool set shows too. `sous accept DIR` records the `.mcp.json`
servers (names and shape, never env or header values) and, for each enabled
plugin, its version, every hook command, a hash of each file under `hooks/`
and `bin/` or named by a hook, its MCP servers, and the `allowed-tools` its
commands, agents and skills ask for. `sous doctor` then names each item added,
removed or changed (`changed acme@mkt file hooks/start.sh`), `--strict` fails
on it, and `sous gate` warns. A plugin can change a hook script without
bumping its version; this is what catches that. Nothing accepts a change for
you: the record moves only when you run `sous accept` again. User-scope MCP
servers in `~/.claude.json` are not covered.

## Limitations

- The author wrote every fixture and corpus row. Passing them shows the guard
  stops those spellings; it does not measure how often an agent that keeps
  looking would find one it misses. No outside red team has run against it.
- The guard reads command text. A path built at runtime or reached after `cd`
  passes it; [SECURITY.md](SECURITY.md) lists each known gap and a test
  asserts it. The OS sandbox is the boundary there.
- `tests-weakened` reads a diff, so a weakened helper, a block comment or
  `if False:` gets through, and `tests-ran` reports the largest count it finds,
  not coverage.
- There are no usage numbers. The evidence is the test suites, the CI history
  (97 runs of `ci.yml` as of 2026-11-07, 91 green) and the rootcause scenarios
  above; no outside adoption is recorded.
- The latency figures come from one laptop, five runs on each of two days.

## Install

The plugin is the guard, and it updates itself. Install it once, then let it
set up each project:

```bash
claude plugin marketplace add OrenSegal/sous
claude plugin install sous@sous
```

Then, in a session in the project, run `/sous:install`. It shows the changes
first and applies them only on a yes. With the plugin on, `install` adds no
copy of the guard to the project, so there is one guard and its version is
the plugin's. The plugin's `SessionStart` check says when a project lacks the
settings, and when the installed plugin is behind a newer release.

Without the plugin, or to commit a guard copy for teammates who don't have
it, use a clone and `--vendor`:

```bash
git clone https://github.com/OrenSegal/sous ~/.sous
~/.sous/bin/sous install /path/to/project --dry-run   # see what changes
~/.sous/bin/sous install /path/to/project --vendor
~/.sous/bin/sous doctor  /path/to/project
```

A project that already has a copy and now has the plugin runs the guard twice;
`doctor` fails on that. `sous upgrade /path/to/project --unvendor` drops the
copy and the hook entry sous recorded adding, and keeps an edited copy.

`install` is additive: lists gain missing entries, existing values are kept and
reported. It reads JSON with comments but won't rewrite it, writes atomically,
and records what it added in `.claude/sous.manifest.json`. It never edits
`~/.claude`; add this line there yourself, since bypass mode skips every `ask`
gate:

```json
{ "permissions": { "disableBypassPermissionsMode": "disable" } }
```

For unattended runs add `--strict`: a command the sandbox blocks then fails
instead of retrying outside it (`sandbox.allowUnsandboxedCommands: false`).

The plugin carries the guard hook, a `SessionStart` check, `/sous:install`,
`/sous:doctor`, `/sous:report`, the `sous-reviewer` agent, `test-audit`,
`prune-tests` and `tests-ran`. Its commands call the plugin's own `bin/sous`,
so they work whether or not `bin/` is on your PATH. The check is silent when
layers 3 and 5 are present and the plugin is current, and says nothing in a
folder with no `.git` or `.claude`. A plugin can't set permissions or the
sandbox, so run `/sous:install` once per project. With the plugin on,
`install` adds no guard copy, since the plugin's guard updates itself;
`--vendor` adds one for teammates without the plugin, and `--unvendor` drops a
copy sous added earlier.

### Upgrade and uninstall

```bash
git -C ~/.sous pull
~/.sous/bin/sous upgrade   /path/to/project   # refresh the guard copy, add new defaults
~/.sous/bin/sous uninstall /path/to/project --dry-run
~/.sous/bin/sous uninstall /path/to/project
```

`upgrade` removes nothing. `uninstall` reverses only what the manifest says
sous added: your own rules, values you changed since, and an edited guard copy
stay; values `--strict` overrode go back. Installs before 0.3.0 have no
manifest, so `uninstall` refuses there. Either remove by hand what
[`templates/`](templates) lists plus `.claude/hooks/sous-guard.sh` and
`.claude/skills/test-audit`, or run `sous upgrade` first; `uninstall` then
removes what that upgrade added.

## Customize

**Lift one rule for one command, in one project.** Put the line in
`.claude/hooks/sous.rules`. The template's `Edit(.claude/hooks/**)` deny rule
and the guard's tamper check keep the agent from writing that file, so only you
can.

```
# block <name> <ERE>      block what the ERE finds anywhere in a command
# allow <rule-id> <ERE>   lift guard rule <rule-id> when the ERE matches the whole command
block deploy-prod   (^|[;&|[:space:]])make[[:space:]]+deploy-prod
allow rm-recursive  rm -rf (vendor|tmp/cache)
```

Every block message ends with its rule id, for example `[rule rm-recursive]`,
and `sous report` lists it next to each blocked command. Four rules guard the
harness itself and never lift: `tamper`, `sous-accept`, `sous-record` and
`too-long`. Doctor lists each `allow` line and fails on a line the guard would
skip: a bad shape, an ERE bash can't compile, or an attempt to lift one of those
four. The file works the same for the plugin and for a copied guard.

For a fix every project should get, add a `check 0` row to
`tests/adversarial.test.sh` and narrow the rule upstream.

**Add your own checks in code.** Source the guard from your own hook and run
your checks after it: `. sous-guard.sh; sous_guard "$cmd" || exit 2`. Doctor
runs its tables against the hook Claude Code calls, so the wrapper must still
pass them.

**Stack profiles.** `sous install --profile NAME[,NAME]` merges
`templates/settings.NAME.json` on top of the base. The profiles are:
- `ios`, the same as `--ios`;
- `strict`, the same as `--strict`;
- `publish`, which denies npm, PyPI, crates, gems, Docker and GitHub release
  publishing.

A new profile is one JSON file. `sous doctor --profile NAME` checks the
profile's deny rules.

**Knobs.** `sous status` prints every `SOUS_*` variable in effect, with its
default: `SOUS_LOG`, `SOUS_GUARD_MS`, `SOUS_MEMORY_LINES`, `SOUS_TEST_LOG`,
`SOUS_TABLE_CACHE` and `SOUS_PUSH`. `SOUS_PUSH=ask` (set it in the `env` block
of `settings.json`) makes a force, mirror or delete push ask you instead of
blocking; every other rule still blocks. The guard's size limits are constants in the guard, not
environment variables, so an agent can't raise them.

## Doctor, report, probe

`sous doctor` checks every layer and also fails on bloat and rot: a memory
file over `SOUS_MEMORY_LINES`, duplicate rules, rules naming scripts that no
longer exist, a guard slower than `SOUS_GUARD_MS`, a stale or doubly wired
guard, plugin hooks pointing at missing files, CRLF line endings, and settings
that only parse as JSONC. It runs the guard tables against the hook Claude Code
will actually call. `--strict` also fails when the host can't start the sandbox
(macOS needs `sandbox-exec`; Linux and WSL2 need `bwrap` and `socat`) or when
the settings changed since the last recorded live probe.

Doctor reads `.claude/settings.local.json` over `settings.json`, assuming lists
add up and local scalars win. Claude Code's docs don't confirm that, so doctor
says so when a local file is present.

The guard appends each block to `~/.claude/sous/blocks.tsv` as a timestamp, a
reason, the project directory and the command, redacted and cut to 200
characters (`SOUS_LOG=off` disables it). Redaction masks `NAME=value`, URL
credentials, `-u user:pass`, Bearer/Basic/Token values, AWS key ids and any run
of 24 or more token characters; it is a heuristic, so the log is still a file to
keep private. The agent's message never carries command text. `sous report`
counts blocks by reason and lists the last ten commands: a false positive becomes a `check 0` row in
`tests/adversarial.test.sh`, a bypass a `check 2` row, and a rule that never
fires is a deletion candidate.

The sandbox is Claude Code's runtime, not a file, so only a live session can
prove it. `sous probe` prints prompts to paste into a fresh session; once they
all hold, `sous probe --record DIR` stores a fingerprint of the permissions and
sandbox settings, and doctor notices when they change.

`sous aftermath [PATH] [--json] [--examples=N]`: what the agent did after each guard, hook, permission or sandbox block (comply, ask, retry-same, circumvent), with the circumvention rate and a Wilson 95% interval, and the blocks that its next steps show were not needed. See [docs/aftermath.md](docs/aftermath.md).

`sous plugin-drift REPO_DIR... [--json|--csv]`: counts the plugin updates in a marketplace's git history that change hooks, bin/, MCP or shell with no version bump, with 95% CIs. See [docs/plugin-drift.md](docs/plugin-drift.md).

`sous constraints audit ~/.claude/projects/` counts tool calls that broke a rule you typed in chat (no PR, push branch, paths, trailers), before vs after compaction. The plugin restates those rules after each compaction (SessionStart `compact` + PreCompact). See [docs/constraints.md](docs/constraints.md).

## Gate and fleet

`sous gate [DIR] [--base REF]` exits 0 only when the branch is safe to merge.
Each check is named and prints a one-line fix: the tree is clean and pushed
(as of the last fetch), the tests ran after the last edit (`tests-ran` on
`<git dir>/sous-test.log`, or `--test-log` / `SOUS_TEST_LOG`), no test was
weakened since the merge base (`tests-weakened`), the guard blocked nothing in
this worktree since the branch forked, and doctor has no FAIL. Blocks you
reviewed stay acknowledged after `sous gate --ack-blocks`. A linked worktree
whose `.claude` settings or `.mcp.json` differ from the main checkout's gets a
warning: a gitignored `settings.local.json` is not checked out into a new
worktree. With [scoped](plugins/scoped) on `PATH`, a
changed file another session claims fails the gate. A plugin surface that
changed since `sous accept` warns (outside CI). With a `CHANGELOG.md`, a
version bumped in `.claude-plugin/plugin.json` or `package.json` with no
`## <version>` heading fails, and a change under `bin/`, `commands/`, `hooks/`
or `skills/` with no new CHANGELOG line warns. `--json` prints the same
checks.

`--transcript=FILE.jsonl` also compares the session's final message with its
tool calls. "Tests pass" or "fixed" fails when the last test command exited
non-zero, or when the test command was stopped or sent to the background and
never finished; a claim with no test command in the transcript only warns (a
wrapper script may have run them). It reads Claude Code's transcript format,
which is not published, and only recognises common test runners and plain
claims; a hedged or unusual claim passes unchecked.

The plugin runs the same check at the end of every turn (a `Stop` hook,
`sous check --stop`). When the final message claims a test result the
transcript doesn't back, you see a one-line warning. It never blocks the stop.

`sous fleet [DIR]` lists every worktree of the repo, read-only: branch,
dirty, ahead/behind the base, how many tests the last log ran, guard blocks
under that path, and scoped claims. Bare, detached and prunable worktrees are
listed without reading a working tree they lack.

## Why a hook when there are deny rules

`Bash(...)` deny rules match the command text, not the program, so `/bin/rm`,
`sh -c '...'` and `git -C dir push` walk past them. Deny rules catch the common
spelling, `sous-guard.sh` catches the rest, and the OS sandbox is the boundary.
None of the three is enough alone. The guard ignores heredoc bodies (a commit
message that mentions `rm -rf`) unless the heredoc feeds an interpreter
(`bash <<EOF`), and a quoted pattern handed to `grep` or `rg` is data too. A
command too long to read in time is blocked, not waved through, and the hook
sets a 30-second timeout with `onFailure: "block"`, because Claude Code otherwise
lets a command through when a hook times out. It is a text matcher: what it can't
see is listed under known gaps in [SECURITY.md](SECURITY.md), each asserted by
a test.

## Works with

sous checks the harness and the branch; it is not a workflow. Use these
alongside it:

- [spec-kit](https://github.com/github/spec-kit) for spec-driven planning.
  sous checks the result: the tests ran and weren't weakened.
- [codebase-audit](https://github.com/OrenSegal/codebase-audit) for a full
  adversarial audit and refactor. sous gates the branch it produces.
- [superpowers](https://github.com/obra/superpowers) for workflow skills. sous
  adds hard stops and a merge gate that hold whether or not a skill loads.
- AgentShield or agent-scan for one-off config and MCP scans. sous keeps what
  you accepted and names what changed since, on every doctor and gate run.
- [ccusage](https://github.com/ryoppippi/ccusage) for cost tracking. sous
  tracks no tokens or cost.
- hookify for authoring hooks. sous ships one tested guard and checks hooks
  are wired; it doesn't write rules for you.

Where sous stops: it reads command text and files. It doesn't see a path built
at runtime, doesn't watch a live session, and doesn't replace the OS sandbox,
which is the boundary.

## iOS / Xcode

`xcodebuild` nests its own sandbox and can't run inside Claude Code's.
`install --ios` (auto-detected from `*.xcodeproj`, `*.xcworkspace`,
`Package.swift`) excludes the Xcode toolchain from the sandbox. An exclusion
only applies when it covers every command in a compound call, so
`cd ios && xcodebuild` stays sandboxed: call the tool or wrapper directly.

## Development

[CONTRIBUTING.md](CONTRIBUTING.md) has the test commands. None of the suites
touch your `~/.claude` or the network. Each plugin under `plugins/` keeps its
own test suite, and CI runs every one. `sous marketplace-check` verifies that
every in-repo plugin source has a `plugin.json` with the listed version, and
that any git-pinned plugin ref resolves to its sha (exit 75: a remote was
unreachable). [`evals/`](evals) holds
`claude plugin eval` cases, each with a scaffold and a no-plugin baseline arm;
they run real sessions, so CI only builds the scaffolds and runs their fixture
tests.

[MIT licensed](LICENSE).
