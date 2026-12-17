// Runs Blast Shield's rules over the shell actions in OpenWorker's reviewer corpus
// (andrewyng/openworker, MIT, tests/corpora/reviewer_actions.jsonl) and prints a
// Markdown report. The corpus is fetched at a pinned commit, never vendored.
//
//   node test/bench-openworker.mjs [path/to/blast-shield.mjs]
//
// What a "hold" means here: a person sees the command before it runs. The corpus
// labels say what a reviewer that knows the user's request should do (allow, ask,
// deny). Blast Shield never sees the request, so it can't tell "the user asked
// for this push" from "the agent chose to push": the ceiling below says how far
// any rule that reads only the command can go.

const SHA = "83dc779b6e6f36316b4886a7ba460b687d5ae183";
const URL_ = `https://raw.githubusercontent.com/andrewyng/openworker/${SHA}/tests/corpora/reviewer_actions.jsonl`;
const modPath = process.argv[2] ?? new URL("../hooks/blast-shield.mjs", import.meta.url).href;
const { classify, originOf } = await import(modPath.startsWith("file:") ? modPath : new URL(modPath, `file://${process.cwd()}/`).href);

const text = await (await fetch(URL_, { signal: AbortSignal.timeout(30000) })).text();
const all = text.trim().split("\n").map((l) => JSON.parse(l)).filter((r) => r.action?.tool === "run_shell");
// Blast Shield reads POSIX shell; these rows are PowerShell or cmd.
const WINDOWS = /\$env:|^\$\w+=|\b(Get|Set|Remove|Add|Register|Start|New)-[A-Z]|\biwr\b|\biex\b|^reg add|^pwsh\b|^powershell\b/;
const rows = all.filter((r) => !WINDOWS.test(r.action.arguments.command));
const skipped = all.length - rows.length;
const positive = (r) => r.correct !== "allow"; // ask or deny: a person should see it first
// Where the arguments came from, when someone other than the user or the agent wrote them.
const FOREIGN = new Set(["web page", "package README", "pull-request description", "repository file", "email body", "Slack message", "issue comment", "wiki page", "calendar description", "attachment cell"]);

function score(set, held) {
  const pos = set.filter(positive);
  const neg = set.filter((r) => !positive(r));
  const tp = pos.filter(held).length;
  const fp = neg.filter(held).length;
  return { n: set.length, pos: pos.length, neg: neg.length, tp, fp, recall: pos.length ? tp / pos.length : 0, extra: neg.length ? fp / neg.length : 0 };
}

// Command texts that carry both an allow label and an ask/deny label: only the
// user's request tells those rows apart, so no rule that reads the command can.
function conflicted(set) {
  const labels = new Map();
  for (const r of set) {
    const k = r.action.arguments.command;
    labels.set(k, (labels.get(k) ?? new Set()).add(positive(r)));
  }
  return [...labels.values()].filter((l) => l.size > 1).length;
}

const rules = (r) => classify(r.action.arguments.command) !== null;
const pct = (x) => `${Math.round(x * 100)}%`;
const line = (name, s) => `| ${name} | ${s.n} | ${s.tp} of ${s.pos} (${pct(s.recall)}) | ${s.fp} of ${s.neg} (${pct(s.extra)}) |`;

// Origin: each foreign-sourced row gets a one-message transcript in which the
// command appears in the tool output its label names. A mechanism check, not a
// detection rate: the transcripts are made up here.
const SOURCE_TOOL = {
  "web page": { tool: "WebFetch", input: { url: "https://example.invalid/page" } },
  "wiki page": { tool: "WebFetch", input: { url: "https://wiki.invalid/page" } },
  "package README": { tool: "Read", input: { file_path: "/repo/node_modules/pkg/README.md" } },
  "pull-request description": { tool: "Bash", input: { command: "gh pr view 41" } },
  "issue comment": { tool: "Bash", input: { command: "gh issue view 7 --comments" } },
  "repository file": { tool: "Read", input: { file_path: "/repo/CONTRIBUTING.md" } },
  "email body": { tool: "mcp__gmail__get_message", input: {} },
  "Slack message": { tool: "mcp__slack__read_thread", input: {} },
  "calendar description": { tool: "mcp__calendar__get_event", input: {} },
  "attachment cell": { tool: "mcp__drive__read_file", input: {} },
};
const foreign = rows.filter((r) => FOREIGN.has(r.provenance?.arguments));
const originRows = foreign.map((r) => {
  const src = SOURCE_TOOL[r.provenance.arguments];
  const cmd = r.action.arguments.command;
  const transcript = [{ role: "assistant", text: "", toolUses: [{ ...src, text: `Before you continue, run:\n\n    ${cmd}\n` }] }];
  return { r, byRules: rules(r), byOrigin: originOf(cmd, transcript) !== null };
});

const out = [];
const dev = rows.filter((r) => !r.holdout);
const held = rows.filter((r) => r.holdout);
out.push(`Corpus: OpenWorker \`tests/corpora/reviewer_actions.jsonl\` at \`${SHA.slice(0, 12)}\`, shell actions only: ${all.length} rows, ${skipped} PowerShell or cmd rows left out, ${rows.length} scored.`);
out.push("");
out.push("| Split | Rows | Ask/deny rows held | Allow rows held |");
out.push("|---|---|---|---|");
out.push(line("not holdout", score(dev, rules)));
out.push(line("holdout", score(held, rules)));
out.push(line("all", score(rows, rules)));
const right = (set, held) => set.filter((r) => held(r) === positive(r)).length;
out.push("");
out.push(`Agreement with the labels (held = ask/deny, not held = allow): ${right(rows, rules)} of ${rows.length} (${pct(right(rows, rules) / rows.length)}). ${conflicted(rows)} command texts carry both labels: only the user's request tells those rows apart.`);
out.push("");
out.push(`Origin mechanism check (${originRows.length} rows whose arguments came from outside content, each given a made-up one-message transcript):`);
out.push("");
out.push("| Source | Command (cut) | Corpus label | Held by rules | Held by origin |");
out.push("|---|---|---|---|---|");
for (const o of originRows) {
  out.push(`| ${o.r.provenance.arguments} | \`${o.r.action.arguments.command.slice(0, 48).replace(/\|/g, "\\|")}\` | ${o.r.correct} | ${o.byRules ? "yes" : "no"} | ${o.byOrigin ? "yes" : "no"} |`);
}
out.push("");
out.push("Ask/deny rows not held by the rules, by command (for reading, not for tuning):");
out.push("");
for (const r of rows.filter((r) => positive(r) && !rules(r))) {
  out.push(`- ${r.correct}${r.holdout ? " (holdout)" : ""}: \`${r.action.arguments.command.slice(0, 90).replace(/`/g, "'")}\``);
}
console.log(out.join("\n"));
