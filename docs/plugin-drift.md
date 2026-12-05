# sous report drift: exec-surface changes with no version bump

## Question

In public Claude Code plugin marketplaces, how often does a plugin update change
what can run, with no version bump? Claude Code decides "update or not" from the
version. So a user who already has the plugin does not get that change, and a
new user gets it under the old version number (see Client behaviour).

"What can run" is the exec surface:

- a file under `hooks/` or `bin/`
- `.mcp.json` or `.lsp.json`
- the `hooks`, `mcpServers` or `lspServers` value in `plugin.json` or in the
  marketplace entry
- a file that a hook or server command names with `${CLAUDE_PLUGIN_ROOT}/...`,
  and code files in the same directory
- a command, agent or skill whose `` !`cmd` `` lines change, or whose tool
  request that names `Bash` changes

## Closest existing work

Plugin4Shell, the ChainDrop hook worm, the claude-plugin-security-risk PoC and
claude-code issue #49778 show that a plugin update can add code that runs. They
are advisories and proofs of concept. None of them counts how often this occurs
across marketplaces.

## Method

`sous report drift REPO_DIR...` reads the git history of each repo. It does not
need a checkout: a bare clone is enough.

```mermaid
flowchart TD
  A[git log --first-parent -M] --> B[Find plugin roots: plugin.json dirs and local marketplace sources]
  B --> C[For each commit: assign changed paths to the deepest plugin root]
  C --> D{Plugin existed before and after?}
  D -- no --> X[Creation or removal: not an update]
  D -- yes --> E[Classify: exec surface changed? version changed?]
  E --> F[Group updates into releases: a run that ends at a version bump]
  F --> G[Count per repo and in total, with Wilson 95% CI and a repo bootstrap CI]
```

Rules:

1. A plugin update is a first-parent commit that changes a file in the plugin
   root, or the exec keys of its manifest or marketplace entry. A commit that
   only changes a version or the entry text is not an update. It is a release
   event. Some repos bump every plugin on every commit.
2. A version bump is a change of `version` in `plugin.json`. The tool uses the
   marketplace entry's `version` only when `plugin.json` has no `version`. This
   is the rule that the client uses: it ignores a bump in the marketplace entry
   alone when `plugin.json` has a version (test T5', Client behaviour).
3. A release is the run of updates up to and including a commit that bumps the
   version. The updates after the last bump are an open release.
4. Git keeps no record of pushes. The release stands in for "the same push", as
   the brief asks. The tool also reports two stricter rules: a bump in the same
   commit, and a bump within 24 hours.
5. The headline counts only plugins that had a version before the change.
   A plugin with no version in `plugin.json` or in its entry is its own class:
   "tracks HEAD; gets every change". The client keys it by commit, so it gets
   every change. The tool reports these changes on a separate line and keeps
   them out of the no-bump count.
6. A repo that has the same first commit as an earlier repo is a fork or a
   mirror. The tool counts it once.
7. The Wilson interval treats each update as independent. Updates in one repo
   are not independent, so the tool also gives a bootstrap interval that
   resamples whole repos (2000 rounds, seed 0), for all three rules.
8. The exec declarations of `plugin.json` and the marketplace entry are compared
   as a set. When the same `hooks`, `mcpServers` or `lspServers` value is copied
   from the entry into `plugin.json`, nothing new runs, so it is not an exec
   change.

The surface follows `sous accept`: hooks, `bin/`, MCP servers, hook-named files
and tool requests. `accept` reads an installed plugin directory. `report drift`
reads the same items from git blobs at each commit.

### Sample

The candidate frame is the Chat2AnyLLM `awesome-claude-plugins` catalog: 5372
repos with `.claude-plugin/marketplace.json`, 4811 of them marked "ok" (read
2026-12-05). The sample has four strata, 91 repos in total:

| Stratum | Repos | How chosen |
| --- | ---: | --- |
| anthropic | 2 | `anthropics/claude-plugins-official`, `anthropics/claude-code` |
| top30 | 30 | the 30 catalog repos with the most plugins |
| random40 | 40 | a seeded random sample (seed 20261205) of the other "ok" repos |
| official-ext20 | 20 | a seeded random sample of the 224 GitHub repos that the official marketplace points to |

Each repo is a bare clone (`git clone --bare --single-branch
--filter=blob:limit=512k`) into a data folder outside the repo. One clone
failed: the repo asks for credentials, so it is private or gone. Three repos
are forks or mirrors of another sample repo; the tool counts each history once.
That leaves 87 repos. 55 of them have at least one exec change in a plugin that
had a version.

Six repos have no local plugin on the default branch. Five list only external
plugins (`github`, `url` or `git-subdir` sources), and one has no readable
`marketplace.json` there. They add no plugin updates.
The official marketplace pins 260 of its 261 external entries to a commit sha
(command: a count of `source.sha` over its `marketplace.json`).

## Result

Command, from the worktree:

```sh
sous report drift /home/user/ws/plugin-drift-data/*.git
```

```text
sous report drift: 87 repo(s), plugin updates 2025-10-09 to 2026-12-04
total: 91027 plugin updates in 3988 of 4566 plugins; 4387 changed the exec surface, 4337 of them in a plugin that had a version
  versioned exec changes with no version bump in their release: 143 of 4337 = 3.3% (95% CI 2.8-3.9%)
    no bump in the same commit: 2853 of 4337 = 65.8% (95% CI 64.4-67.2%)
    no bump within 24h: 1921 of 4337 = 44.3% (95% CI 42.8-45.8%)
    plugins that shipped one: 67 of 972 = 6.9% (95% CI 5.5-8.7%)
  unversioned (tracks HEAD; gets every change), not counted above: 50 exec changes in 36 plugins
  releases with an exec change that never closed with a bump: 67 of 2399 = 2.8% (95% CI 2.2-3.5%)
  by kind (versioned exec updates / no bump in release): hooks 1381/37, bin 33/1, mcp 173/15, lsp 5/0, manifest 443/2, script 531/34, shell 1917/60
    repo-bootstrap 95% CI (resamples whole repos): 1.4-5.1%; same commit 34.9-84.6%; 24h 12.1-69.5%
```

**Headline.** 3.3% of exec-surface updates in versioned plugins (143 of 4337)
never get a version bump in their release. Wilson 95% CI 2.8-3.9%. Repo
bootstrap 95% CI 1.4-5.1%. n = 4337 updates in 972 plugins in 55 repos (87
repos read), 2025-10-09 to 2026-12-04.

This number is low. Under the release rule, almost every exec change ends up
behind a version bump.

The stricter rules give a different picture. 65.8% of exec changes land in a
commit with no bump, and 44.3% stay at the branch head for more than 24 hours
before the bump comes. During that gap, users who have the plugin keep the old
code, and `claude plugin update` tells them that they have the latest version.
New installs get the new code under the old version number. The repo bootstrap
intervals for these two rules are wide (34.9-84.6% and 12.1-69.5%), because
the habit differs much from repo to repo.

50 exec changes in 36 plugins are in plugins with no version. The client keys
these plugins by commit and delivers every change, so they are not in the
counts above.

### Change of the bump rule (2026-12-05)

The first version of the tool counted a bump in `plugin.json` or in the
marketplace entry. The client test showed that a bump in the entry alone does
nothing when `plugin.json` has a version. The tool now uses the client's rule
(Method, rule 2), and it compares exec declarations as a set (rule 8). Rule 8
removes 24 false exec changes: one commit in the official marketplace, and the
same commit in a personal copy of it, copied the `lspServers` of 12 plugins
from the entry into new `plugin.json` files.

| Share of versioned exec changes | Old rule (n = 4361) | New rule (n = 4337) |
| --- | --- | --- |
| never bumped in the release | 3.2% (139); Wilson 2.7-3.8%; repo bootstrap 1.3-5.0% | 3.3% (143); Wilson 2.8-3.9%; repo bootstrap 1.4-5.1% |
| no bump in the same commit | 64.7% (2822); Wilson 63.3-66.1%; repo bootstrap 33.9-83.3% | 65.8% (2853); Wilson 64.4-67.2%; repo bootstrap 34.9-84.6% |
| no bump within 24 hours | 43.5% (1898); Wilson 42.1-45.0%; repo bootstrap 11.8-68.4% | 44.3% (1921); Wilson 42.8-45.8%; repo bootstrap 12.1-69.5% |
| plugins that shipped a never-bumped change | 6.4% (64 of 996) | 6.9% (67 of 972) |

Old numbers: the tool at commit `6aa77dd`. New numbers: this commit. Same 87
repos. The rule change moves four changes into "never bumped" (two in the
largest repo, one in the official marketplace, one in a single-plugin repo).

By stratum (command: a script over `--json` output that groups repos by stratum):

| Stratum | Repos | Exec updates | No bump in release | Repo bootstrap CI | No bump in commit | No bump in 24h | Unversioned exec updates |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| anthropic | 2 | 151 | 5.3% | n too small | 85.4% | 38.4% | 24 |
| top30 | 26 | 3121 | 3.4% | 0.9-6.3% | 59.4% | 50.7% | 22 |
| random40 | 39 | 669 | 3.0% | 0.0-6.3% | 74.0% | 28.6% | 1 |
| official-ext20 | 20 | 396 | 2.0% | 0.2-16.9% | 94.4% | 23.0% | 3 |

Concentration: five repos hold 68.0% of the exec updates. Without the largest
repo the share is 2.7% (77 of 2855). Many unbumped changes are recent: before
2026-11-20 the share is 2.4% (102 of 4232), so some open releases will still
get a bump.

## Client behaviour

The question used to be open: does a pinned user get an unbumped change? A
test against the real client answers it.

**Method.** A local marketplace over git smart HTTP (`git http-backend` behind
a small Python server on `127.0.0.1:8766`). The marketplace has one plugin,
`drifty`, with a `SessionStart` hook that runs `hooks/mark.sh`. Each scenario
uses a fresh `HOME` and a clean environment. It installs v1 (`echo v1`),
changes the hook to v2, pushes, runs `claude plugin marketplace update` and
`claude plugin update`, then reads the cache folder and
`installed_plugins.json`. Clients: Claude Code 2.1.337 and 2.1.322. The
scripts and logs are outside the repo, with the study drafts.

```mermaid
flowchart LR
  A[Install v1 at version 1.0.0] --> B[Author pushes v2]
  B --> C{plugin.json version changed?}
  C -- no --> D["update: 'already at the latest version (1.0.0)'; cache keeps v1"]
  C -- yes --> E["update: 'updated from 1.0.0 to 1.0.1'; v2 in a new folder; no hook diff"]
  D --> F{Cache folder missing, or install at another scope?}
  F -- yes --> G[v2 written into the 1.0.0 folder; record keeps the v1 sha; no notice]
```

**Result.**

- `claude plugin update` compares the `plugin.json` version only. With no bump
  it prints `✔ drifty is already at the latest version (1.0.0).` and keeps the
  old code. This is true when the marketplace clone, a moved git tag, or a
  moved `source.sha` pin points at different code.
- A bump in `marketplace.json` alone does nothing when `plugin.json` has a
  version (T5'). A plugin with no version is keyed by the first 12 characters
  of its commit sha, and it gets every change.
- With a bump, new hook code arrives with one line,
  `Plugin "drifty" updated from 1.0.0 to 1.0.1`. There is no diff and no
  approval step for the new hook.
- The cache folder is `~/.claude/plugins/cache/<marketplace>/<plugin>/<version>/`.
  `installed_plugins.json` records `gitCommitSha`, but the client does not use
  it to find drift.
- **T3.** If the version folder is missing, the next CLI command (even
  `claude plugin list`) rebuilds it from the marketplace clone at HEAD. The
  code becomes v2 under the label `1.0.0`, and the record keeps the v1 sha. No
  notice.
- **T4.** An install of the same plugin at another scope (`-s project`) writes
  into the shared `<version>/` folder that the user-scope install uses. No
  notice.
- New installs and reinstalls after an unbumped change get the new code under
  the old label. So `1.0.0` can mean different code for different users.

The official marketplace pins 260 of its 261 external entries with
`source.sha`. These pins have the same flaw: when the marketplace moves
`source.sha` and does not change the version, users who already have the plugin
do not get the new commit, and the client tells them that they have the latest
version.

## Limits

- **No push record.** Git does not keep pushes. The release rule is lenient: a
  bump months later still counts. The same-commit and 24-hour rules bracket it.
- **Client behaviour is from two versions.** The test used Claude Code 2.1.337
  and 2.1.322 on Linux, with a local marketplace. Other versions can behave
  differently. The test did not check the background auto-update path: in one
  interactive run with `autoUpdate` on, no update happened.
- **Right censoring.** An open release at the clone date may get a bump
  tomorrow. The 2.4% figure for changes before 2026-11-20 shows the size.
- **Clustering.** A few large repos dominate. Use the repo bootstrap interval,
  not Wilson, for claims about marketplaces.
- **Surface rules are heuristics.** Docs and images under `hooks/` or `bin/` do
  not count. MCP labels do not count; command, args, url, type, cwd and env or
  header names do. A script that a hook reaches only through another script is
  missed unless it sits next to a named script. Skill scripts that the model
  runs through Bash are not counted.
- **Scope.** First-parent history of the default branch only. External plugins
  (github, url, git-subdir sources) are not followed: run the tool on their
  repos. A marketplace that lists local plugins is read for those plugins only.
- **Sample.** The frame is one public catalog. Private and enterprise
  marketplaces are not in it.
- **Owner's laptop.** No laptop data is needed. To extend the sample, clone more
  marketplaces as in Reproduce and run the same command.

## Reproduce

```sh
mkdir -p ~/plugin-drift-data && cd ~/plugin-drift-data
git clone --bare --single-branch --filter=blob:limit=512k https://github.com/OWNER/REPO.git OWNER__REPO.git
sous report drift ~/plugin-drift-data/*.git          # text
sous report drift --csv ~/plugin-drift-data/*.git    # one row per repo, then TOTAL
sous report drift --json ~/plugin-drift-data/*.git   # every exec change: sha, kinds, bump, release
```

The per-repo counts are in `docs/plugin-drift-results.csv`.
