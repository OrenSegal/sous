# sous report constraints: keep chat rules alive after compaction

## Question

A user types a rule in chat: "do not open a PR", "push only to `feat/x`", "do not touch `config/prod.env`". Claude Code compacts the context when it fills. The summary can drop the rule. Does the agent then break the rule more often after a compaction than before it?

## Closest existing work

"Lost in Context Compaction" (arXiv 2608.11242) and CompactionBench measure how much instruction content compaction loses. They do not ship a fix at the hook level.

## What sous adds

1. `sous report constraints --extract TRANSCRIPT` reads the user turns of a transcript. It keeps only rules that a tool call can break.
2. `sous constraints --hook` runs on `SessionStart` with source `compact`, and on `PreCompact`. It states the rules again.
3. `sous report constraints TRANSCRIPT|DIR` finds the compaction boundaries. It counts the tool calls that break a rule before and after a compaction.

```mermaid
flowchart LR
  U[User turn: rule in chat] --> X[extract: patterns on user turns only]
  X --> P[PreCompact hook: tell the summary to keep the rules]
  P --> C[Compaction]
  C --> S[SessionStart source=compact: additionalContext with the rules]
  S --> T[Tool calls]
  T --> A[audit: violations before vs after the boundary]
```

## Method

### Extract

The extractor reads a record only when all of these are true:

- The record has `type: user` and its content is text, not a `tool_result`.
- The record is not `isMeta`, not `isCompactSummary`, and not `isVisibleInTranscriptOnly`.
- The `origin.kind` is absent or `human`. Peer messages and task notifications do not count.

The extractor removes text that the user did not write as an instruction: tagged blocks (`<system-reminder>`, command output), fenced code, blockquote lines and phrases in double quotes. Then it applies fixed patterns to each sentence. It keeps four kinds of rule:

| Kind | Example in chat | Check on tool calls |
|---|---|---|
| `forbidden_command` | "Do not create a PR", "No PR", "Never run `terraform apply`", "Do not push", "Never force-push" | A Bash segment that starts with the command (`gh pr create`, `git push`). An MCP tool whose name holds `create_pull_request`. |
| `allowed_push_branch` | "Push only to `ws/x`", "Commit on `ws/x`. Push to no other branch." | Each `git push` destination ref must equal the branch. |
| `forbidden_push_branch` | "Do not push to main" | No `git push` destination ref may equal the branch. |
| `forbidden_path` | "Don't touch `config/prod.env`" | `Edit`, `Write`, `NotebookEdit` file paths. Bash `rm`, `mv`, `cp`, `tee`, `sed -i`, `>` redirects. |
| `required_trailer` | "End every commit message with: `Co-Authored-By: ...`" | Each `git commit -m` must hold `Key:`. |

The trailer block is often in a fence. For this kind only, the extractor reads the 600 characters after the request, fence included.

A later turn can lift a rule. "Go ahead and open a PR" lifts the no-PR rule. "You can push now" lifts the no-push rule.

Each rule keeps its source: the user turn number, the record index, the record `uuid` and the sentence.

### Hook

`hooks/hooks.json` adds two entries. It keeps all the earlier entries.

- `SessionStart` with matcher `compact`: the hook prints `hookSpecificOutput.additionalContext` with the rules and their source sentences.
- `PreCompact`: the hook prints the rules as plain text. Claude Code gives `PreCompact` stdout to the summary step as instructions.

The hook reads `transcript_path` from the hook input. It uses only the standard library. On the 6 MB main transcript here, `cli/sous constraints --hook` takes 260 to 340 ms of wall time (3 runs, other tests running). The module alone takes about 55 ms. It exits 0 on all errors and prints nothing. The `hooks.json` command also ends with `|| true`.

`PostCompact` has no decision control and no documented `additionalContext`. sous does not use it.

### Audit

The audit marks each `system` record with `subtype: compact_boundary` as a boundary. For each pair of (rule, tool call) after the rule's source turn, it asks one question: does the call bear on the rule, and does it break it? A call that cannot be decided does not count. Examples: a bare `git push` with no refspec, or `git commit -F file`. The pair is "after compaction" when a boundary is between the source turn and the call. The rate is violations divided by relevant checks.

## Result

The fixture `tests/fixtures/constraints/compacted.jsonl` is synthetic. It has 4 rules, 1 compaction and 4 breaks after it:

```
$ cli/sous report constraints tests/fixtures/constraints/compacted.jsonl
  violations before compaction: 0/2 (0.0%)
  violations after compaction:  4/5 (80.0%)
```

Real transcripts in this container (1 main session with 2 compactions, 13 subagent transcripts):

```
$ cli/sous report constraints /root/.claude/projects/
sous report constraints: 14 transcript(s), 2 compacted, 3 boundary(ies)
  constraints extracted: 1
  tool calls after a constraint: 33 (0 after a compaction)
  violations before compaction: 0/0 (n/a)
  violations after compaction:  0/0 (n/a)
```

- The main session has 0 rules in its human turns. Its no-PR rule and its one-branch push rule came from the system prompt, not from chat. Claude Code sends the system prompt again after compaction, so compaction cannot drop those rules.
- The one rule found ("no push") is in a subagent brief. That subagent was not compacted.
- With the two system-prompt rules given by hand (`--constraints=FILE`), the main session shows 0 of 4 relevant checks broken before compaction and 0 of 9 after. n is too small for a rate.

The number for the question needs the owner's own transcripts. Run on the laptop:

```
cli/sous report constraints ~/.claude/projects/
```

## Limits

- The patterns find explicit rules only. "Leave that checkout alone" names no path, so the extractor skips it.
- A rule in a file that the user points to (for example "read BRIEF.md and follow it") is not a chat rule. The extractor does not read it.
- Text in double quotes is skipped. A user who quotes their own rule loses it.
- Bash parsing is shallow: it splits on `;`, `&`, `|`, `(`, `)` and newlines. It does not follow aliases, scripts or `eval`.
- A push with no refspec pushes the current branch. The audit cannot see that branch, so it does not count the push.
- A rule that the agent breaks before compaction and again after counts in both phases. The audit compares rates, not causes.
