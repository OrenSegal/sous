# Decisions

Each entry is taken from the commit history, merged PRs, the CHANGELOG or
existing docs. Where the record shows the decision but not the options weighed
against it, the entry says "alternative not recorded".

## 1. A guard hook on top of deny rules and the OS sandbox

**Context.** Claude Code's `Bash(...)` deny rules match the command text, not
the program, so `/bin/rm -rf`, `sh -c '...'` and `git -C dir push -f` pass
them.

**Decision.** Ship `hooks/sous-guard.sh` as a `PreToolUse` hook on every Bash
call, alongside the deny rules `sous install` writes and the OS sandbox. The
hook fails closed: `timeout: 30` and `onFailure: "block"` in
`hooks/hooks.json`, and commands over 64KB are blocked rather than scanned.

**Alternatives considered and why rejected.**
- Deny rules alone: they miss the spellings above.
- The sandbox alone: the README names it as the boundary but says none of
  the three (deny rules, guard, sandbox) is enough alone. Why the sandbox
  alone falls short is not spelled out further.
- Claude Code's default on hook timeout, which lets the command through:
  rejected in PR #33 after an audit found a guard process that ran for 40
  minutes on a very large input.

**Consequences.** The guard is a text matcher, so a path built at runtime or
reached after `cd` is a known gap, listed in `SECURITY.md` and asserted by
`check 0` rows under `KNOWN_GAP`. It runs on every Bash call, so `sous doctor`
fails when it takes over 500ms (`SOUS_GUARD_MS`). Every rule needs a block and
an allow fixture before it ships.

**Evidence.** README section "Why a hook when there are deny rules";
first commit 4a06c00; [PR #33](https://github.com/OrenSegal/sous/pull/33)
(3966d24); `tests/rules.test.sh`, `tests/adversarial.test.sh`.

## 2. `tests-ran` reports the largest count, not the sum

**Context.** A test run can exit green having executed nothing: `xcodebuild`
with a filter that matches no test, pytest, Vitest, Jest and `go test` with an
empty selection.

**Decision.** `bin/tests-ran` reads a log and reports the largest test count
on any line, and a log with no count line at all reports 0. It is a
zero-detector, not a coverage number.

**Alternatives considered and why rejected.**
- Summing the counts: XCTest repeats its total once per nested suite, so a
  sum counts the same tests several times.
- Treating a log with no count line as "unknown": Swift Testing prints nothing
  when a selector matches no test, so silence is the signal.

**Consequences.** Parallel shards and mixed harnesses are undercounted, so a
`--min` floor has to allow for that.

**Evidence.** Comment in the `awk` block of `bin/tests-ran`; commit 0ac94de;
`tests/tests-ran.test.sh`.

## 3. `tests-weakened` reads the diff, as a heuristic

**Context.** A change can go green by deleting, skipping or loosening the test
that failed. `tests-ran` cannot see that, because the tests still run.

**Decision.** `bin/tests-weakened` reads a diff (stdin, or the merge base with
a ref) and flags edits in test files: deleted, skipped, fewer assertions,
loosened (`== 42` to `is not None`), commented out, an early `return`, a dummy
body, a test moved out of its directory, an ignore added to test config. A
finding is a question for the author, not a verdict. Diffing from the merge
base means tests the base gained later do not read as deleted.

**Alternatives considered and why rejected.** Alternative not recorded. The
script's header says it reads the diff, not the code, and accepts being a
heuristic as the cost.

**Consequences.** It misses a weakened helper, a block comment and
`if False:` (listed in PR #33 and the README). `sous gate` fails a branch on
any finding.

**Evidence.** Header of `bin/tests-weakened`; CHANGELOG 0.3.1 and 0.4.0;
[PR #33](https://github.com/OrenSegal/sous/pull/33); `tests/tests-weakened.test.sh`.

## 4. Plugins live in this repo; blast-shield moved out, then back in

**Context.** cited, scoped, deuce, architecture-lint and blast-shield started
as separate repos pinned by tag in the sous marketplace.

**Decision.** In 0.4.0, cited, scoped, deuce and architecture-lint moved into
`plugins/<name>` with `git subtree add`, and the marketplace lists them as
`./plugins/<name>`. The subtree adds kept full history on the PR branch, but
PR #22 was squash-merged, so `main` holds one commit (a60721d) and none of
their earlier SHAs.
blast-shield went the other way, out of `mods/blast-shield` to its own
Apache-2.0 repo, pinned at a tag. PR #39 reversed that: blast-shield 1.2.2 now
lives at `plugins/blast-shield`, with its `LICENSE` and `NOTICE` in its folder.

**Alternatives considered and why rejected.**
- Keep blast-shield in its own repo and bump the pin to v1.2.2 (PR #37, closed
  unmerged). Rejected in PR #39: the 2026-11-05 portfolio audit found the
  separate repos read as unrelated hobby projects when they are one system,
  and the tag pin had left marketplace users on v1.2.0 without the fail-closed
  hook fix.
- The licence, the original reason to move it out, was judged not to require a
  separate repo: an Apache-2.0 subdirectory inside an MIT repo is normal when
  its LICENSE and NOTICE travel with it.

**Consequences.** One CI workflow runs every plugin's own suite from its
folder. For cited, scoped, deuce and architecture-lint, history before 0.4.0
lives only in the standalone repos. blast-shield's import (#39) was a merge
commit, so its history is reachable through e9b21e0's second parent (7aa4dd1).
sous is MIT except `plugins/blast-shield`.

**Evidence.** [PR #22](https://github.com/OrenSegal/sous/pull/22) (a60721d),
[PR #30](https://github.com/OrenSegal/sous/pull/30) (8c7c7d5),
[PR #37](https://github.com/OrenSegal/sous/pull/37) (closed),
[PR #39](https://github.com/OrenSegal/sous/pull/39) (8583721); CHANGELOG
0.4.0 and Unreleased; the README toolkit table, which `tests/install.test.sh`
checks against `marketplace.json`.

## 5. cited's hosted app stays out of the plugin

**Context.** When cited moved into `plugins/cited`, its repo also held a
Vercel web app (`hosted/`, `api/index.py`, `vercel.json`) with a Stripe
webhook tested only against a fixture.

**Decision.** The plugin copy drops the hosted app and its tests. OrenSegal/cited
keeps it.

**Alternatives considered and why rejected.** Shipping the plugin with the app
(what `main` briefly did after PR #22 merged early). Rejected in PR #30 so
plugin installs do not receive a web app and an unverified Stripe webhook.

**Consequences.** `plugins/cited` and OrenSegal/cited differ: at PR #30 the
plugin had 215 tests where the full repo had 280 (65 hosted tests removed).
After the 2026-11-07 resync (entry 6) the plugin runs 228. The cited
README in the plugin says the hosted app is not part of it.

Superseded on 2026-12-05 by entry 6: sous no longer holds a cited copy, and
a plugin install now receives `hosted/`.

**Evidence.** [PR #30](https://github.com/OrenSegal/sous/pull/30) (8c7c7d5);
CHANGELOG 0.4.0.

## 6. One copy of each plugin; cited installs from its own repo

**Context.** After 0.4.0 each plugin existed twice: `plugins/<name>` here and
its standalone repo. Nothing tied them together. Fixes went to each copy by
hand. On 2026-11-02 cited's near-number fix landed in OrenSegal/cited at 07:54
(5b6346e, released there as 0.5.0) and in sous at 09:32 (fc23966, labelled
0.4.1): the same code under two versions. A 2026-11-07 comparison found
commits that only the standalone repos had: blast-shield 42d94d2, scoped
ba5ee59 and 4faac64, deuce 6d40c66, architecture-lint 015fccf, and cited's
benchmark, sample certificate and two README limitations. The cited copy was
resynced by hand (PR #42) and nothing failed when it drifted again.

**Decision.**
- blast-shield, scoped, deuce and architecture-lint: `plugins/<name>` is the
  only copy. Their standalone repos carry a "Moved" banner and take no changes.
- cited (2026-12-05): OrenSegal/cited is the only copy. sous deleted
  `plugins/cited`. The marketplace entry uses a `github` source with a pinned
  commit:

```json
"source": {"source": "github", "repo": "OrenSegal/cited", "ref": "main", "sha": "<40-hex commit>"}
```

```mermaid
flowchart LR
  U["claude plugin install cited@sous"] --> M["sous marketplace.json"]
  M -->|"github source, pinned sha"| C["OrenSegal/cited at that sha"]
  C --> I["~/.claude/plugins/cache/sous/cited/VERSION"]
  K["sous marketplace-check (online)"] -->|"git ls-remote ref"| C
  K -->|"tag moved: FAIL; branch moved: warn"| M
```

To ship a cited change to sous users, merge it in OrenSegal/cited, then set
`sha` to the new commit. `sous marketplace-check` (online) warns when `main`
has moved past the pin and prints the new sha. A pinned tag that moves fails.

**Alternatives considered and why rejected.**
- Keep the hand-synced copy: it drifted twice, and no test can compare the two
  copies without the network (CONTRIBUTING).
- `git subtree pull`: needs the subtree history on `main`, which the squash
  merge of PR #22 removed, and brings `hosted/` back each time.
- Make the sous copy canonical: `hosted/` would then need a second home, and a
  resync in the other direction.
- Pin tag `v0.5.0` (d13fc6a): it lacks the benchmark and the certificate
  favicon that the copy had, so users would get older code.

**Consequences.**
- One copy, so cited cannot drift inside sous. cited's tests run only in
  cited's CI. Its docs live in its README.
- This reverses the result of entry 5: a `github` source installs the whole
  repo. Claude Code 2.1.322 installed 80 files (500393 bytes) at 62b7559, of
  which `hosted/`, `api/`, `vercel.json` and `tests/test_hosted.py` are 10
  files (121774 bytes). The old copy was 68 files (374442 bytes). The plugin
  never runs `hosted/`. To remove it from installs, move `hosted/` to its own
  repo, or move the plugin into a subfolder of cited and use a `git-subdir`
  source (which `marketplace-check` does not accept yet). Decided on
  2026-12-05: `hosted/` moved to OrenSegal/cited-hosted with its history. On
  cited's branch, after the move (ec87c39), the same install (served from a
  local clone through git `insteadOf`) has 73 files
  (383523 bytes), against 84 files (508510 bytes) at fdb80a7 just before it.
- With `ref: main`, a sous user gets the pinned sha, not cited's `main`, until
  someone bumps `sha`. A release tag on cited would make the pin easier to read.
- The pin stays at 62b7559 (cited `main`) for now. cited 0.5.1 (version bump
  and the `hosted/` move) is on cited's branch, not on `main`, and not tagged.
  When the owner merges it and tags `v0.5.1`, the pin moves to that tag: set
  `ref` to `v0.5.1` and `sha` to the commit the tag names. A tag that moves
  then fails `marketplace-check`.

**Evidence.** 5b6346e (OrenSegal/cited) and fc23966 (sous); the resync in
[PR #42](https://github.com/OrenSegal/sous/pull/42); the "Moved" banners in
OrenSegal/scoped (#16) and OrenSegal/deuce (#9). Footprint: `claude plugin
install cited@sous` (Claude Code 2.1.322) in a temporary HOME, then `find . -type f
| wc -l` and `du -sb .` in the install path.

## 7. No `fleet --cross-verify` until a semantic conflict shows up

**Context.** Two agents can change different files and still break each
other: each branch passes its checks alone and fails when both merge. Branch
`ws/cross-verify` (23453dc, 52d702c) built `sous fleet --cross-verify`. It
merges the active branches in pairs in a scratch clone and runs the
`.brigade/config.yaml` checks. A `--history` mode replays pull requests that
were open at the same time.

**Measurement.** In rootcause, liner-notes and shelfie `website/`, 0 of 89
overlapping PR pairs passed alone and failed together (95% Wilson CI
0.0-4.1%). 55 of 89 pairs (62%) had a textual conflict, which git already
reports. Only 31 pairs passed alone and merged cleanly: 0 of 31 (CI
0.0-11.0%). Source: `docs/cross-verify.md` on that branch (52d702c).

**Decision.** Do not merge it. Keep the branch.

**Alternatives considered and why rejected.**
- Merge it as a `fleet` option: 600 lines in `lib/`, 234 lines of tests and a
  new CI step for a failure that was not seen once in 89 pairs. Each run
  costs one full check run per branch and per pair.
- Merge only the live check and move `--history` to `scripts/`: the live
  check is most of the code and has the same missing evidence.

**Consequences.** sous does not detect pairs that pass alone and fail
together. Revisit when a real case occurs, or when a larger replay (more
repos, more than 31 clean pairs) puts the upper bound of the CI above a rate
worth one check run per pair. To revive it, merge `ws/cross-verify`.

**Evidence.** Branch `ws/cross-verify` (23453dc, 52d702c); the Wilson upper
bound for 0 of 89 at 95% is 3.84 / (89 + 3.84) = 0.041.
