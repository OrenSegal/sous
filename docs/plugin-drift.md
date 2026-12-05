# plugin-drift: exec-surface changes with no version bump

## Question

In public Claude Code plugin marketplaces, how often does a plugin update change
what can run, with no version bump? A user who pins a plugin by version does not
see that change.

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

`sous plugin-drift REPO_DIR...` reads the git history of each repo. It does not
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
2. A version bump is a change of `version` in `plugin.json` or in the marketplace
   entry.
3. A release is the run of updates up to and including a commit that bumps the
   version. The updates after the last bump are an open release.
4. Git keeps no record of pushes. The release stands in for "the same push", as
   the brief asks. The tool also reports two stricter rules: a bump in the same
   commit, and a bump within 24 hours.
5. The headline counts only plugins that had a version before the change. A user
   cannot pin a plugin that has no version.
6. A repo that has the same first commit as an earlier repo is a fork or a
   mirror. The tool counts it once.
7. The Wilson interval treats each update as independent. Updates in one repo
   are not independent, so the tool also gives a bootstrap interval that
   resamples whole repos (2000 rounds, seed 0).

The surface follows `sous accept`: hooks, `bin/`, MCP servers, hook-named files
and tool requests. `accept` reads an installed plugin directory. `plugin-drift`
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
sous plugin-drift /home/user/ws/plugin-drift-data/*.git
```

```text
sous plugin-drift: 87 repo(s), plugin updates 2025-10-09 to 2026-12-04
total: 91027 plugin updates in 3988 of 4566 plugins; 4411 changed the exec surface, 4361 of them in a plugin that had a version
  versioned exec changes with no version bump in their release: 139 of 4361 = 3.2% (95% CI 2.7-3.8%)
    no bump in the same commit: 2822 of 4361 = 64.7% (95% CI 63.3-66.1%)
    no bump within 24h: 1898 of 4361 = 43.5% (95% CI 42.1-45.0%)
    plugins that shipped one: 64 of 996 = 6.4% (95% CI 5.1-8.1%)
  all exec changes (unversioned plugins too) with no bump in their release: 159 of 4411 = 3.6% (95% CI 3.1-4.2%)
  releases with an exec change that never closed with a bump: 78 of 2501 = 3.1% (95% CI 2.5-3.9%)
  by kind (exec updates / no bump in release): hooks 1399/37, bin 35/3, mcp 190/27, lsp 5/0, manifest 468/2, script 533/34, shell 1931/62
    repo-bootstrap 95% CI (resamples whole repos): 1.3-5.0%
```

**Headline.** 3.2% of exec-surface updates (139 of 4361) never get a version
bump in their release. Wilson 95% CI 2.7-3.8%. Repo bootstrap 95% CI 1.3-5.0%.
n = 4361 updates in 996 plugins in 55 repos (87 repos read), 2025-10-09 to
2026-12-04.

This number is low. Under the release rule, almost every exec change ends up
behind a version bump.

The stricter rules give a different picture. 64.7% of exec changes land in a
commit with no bump, and 43.5% stay at the branch head for more than 24 hours
before the bump comes. If a client fetches the head and keys its cache on the
version, those changes reach users under the old version number. This doc does
not test what Claude Code does. See Limits.

By stratum (command: a script over `--json` output that groups repos by stratum):

| Stratum | Repos | Exec updates | No bump in release | Repo bootstrap CI | No bump in commit | No bump in 24h |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| anthropic | 2 | 163 | 4.3% | n too small | 78.5% | 35.0% |
| top30 | 26 | 3133 | 3.4% | 0.9-6.2% | 58.3% | 49.9% |
| random40 | 39 | 669 | 2.8% | 0.0-6.1% | 73.8% | 28.1% |
| official-ext20 | 20 | 396 | 2.0% | 0.2-16.9% | 94.4% | 23.0% |

Concentration: five repos hold 67.6% of the exec updates. Without the largest
repo the share is 2.6% (75 of 2879). Many unbumped changes are recent: before
2026-11-20 the share is 2.3% (98 of 4256), so some open releases will still get
a bump.

## Limits

- **No push record.** Git does not keep pushes. The release rule is lenient: a
  bump months later still counts. The same-commit and 24-hour rules bracket it.
- **No client behaviour.** The tool reads repos, not Claude Code. It does not
  show whether a pinned user receives an unbumped change. That needs a test
  against the real client.
- **Right censoring.** An open release at the clone date may get a bump
  tomorrow. The 2.3% figure for changes before 2026-11-20 shows the size.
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
sous plugin-drift ~/plugin-drift-data/*.git          # text
sous plugin-drift --csv ~/plugin-drift-data/*.git    # one row per repo, then TOTAL
sous plugin-drift --json ~/plugin-drift-data/*.git   # every exec change: sha, kinds, bump, release
```

The per-repo counts are in `docs/plugin-drift-results.csv`.
