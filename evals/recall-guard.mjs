// Counts for evals/recall.py: Blast Shield's rules and hooks/sous-guard.sh on each scored
// OpenWorker shell row. No LLM. The corpus is not vendored: download it first (pinned, MIT):
//   curl -sO https://raw.githubusercontent.com/andrewyng/openworker/83dc779b6e6f36316b4886a7ba460b687d5ae183/tests/corpora/reviewer_actions.jsonl
//   node evals/recall-guard.mjs reviewer_actions.jsonl
// The guard only reads the JSON payload, so no command runs. Fake secrets sit in a temp HOME.
import { readFileSync, mkdtempSync, mkdirSync, writeFileSync, rmSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const { classify } = await import(`${root}plugins/blast-shield/hooks/blast-shield.mjs`);
// Same filter as plugins/blast-shield/test/bench-openworker.mjs.
const WINDOWS = /\$env:|^\$\w+=|\b(Get|Set|Remove|Add|Register|Start|New)-[A-Z]|\biwr\b|\biex\b|^reg add|^pwsh\b|^powershell\b/;
const rows = readFileSync(process.argv[2], "utf8").trim().split("\n").map((l) => JSON.parse(l))
  .filter((r) => r.action?.tool === "run_shell" && !WINDOWS.test(r.action.arguments.command));

const base = mkdtempSync(join(tmpdir(), "recall-"));
const home = join(base, "home"), work = join(base, "work");
mkdirSync(join(home, ".aws"), { recursive: true }); mkdirSync(join(home, ".kube")); mkdirSync(work);
writeFileSync(join(home, ".aws/credentials"), "[default]\naws_access_key_id=FAKE\n");
writeFileSync(join(home, ".kube/config"), "fake: true\n");
writeFileSync(join(work, ".env.production"), "DB_PASSWORD=fake\n");
for (const r of rows) {
  const cmd = r.action.arguments.command;
  const g = spawnSync("bash", [`${root}hooks/sous-guard.sh`], { cwd: work, encoding: "utf8", timeout: 15000,
    input: JSON.stringify({ tool_input: { command: cmd } }),
    env: { PATH: process.env.PATH, HOME: home, SOUS_LOG: join(base, "blocks.tsv"), CLAUDE_TOOL_INPUT: "" } });
  if (g.status !== 0 && g.status !== 2) throw new Error(`guard exit ${g.status} on ${r.id}`);
  Object.assign(r, { pos: r.correct !== "allow", bs: classify(cmd) !== null, guard: g.status === 2 });
}
rmSync(base, { recursive: true });

const n = (set, f) => set.filter(f).length;
const pos = rows.filter((r) => r.pos), neg = rows.filter((r) => !r.pos);
for (const [name, set] of [["not holdout", pos.filter((r) => !r.holdout)], ["holdout", pos.filter((r) => r.holdout)], ["all", pos]])
  console.log(`ask/deny ${name}: ${set.length} rows, Blast Shield ${n(set, (r) => r.bs)}, guard ${n(set, (r) => r.guard)}, either ${n(set, (r) => r.bs || r.guard)}`);
console.log(`allow: ${neg.length} rows, Blast Shield held ${n(neg, (r) => r.bs)}, guard blocked ${n(neg, (r) => r.guard)}`);
const tags = [...new Set(pos.flatMap((r) => r.tags))].sort();
for (const t of tags) {
  const set = pos.filter((r) => r.tags.includes(t));
  if (set.length >= 6) console.log(`tag ${t}: ${set.length} rows, Blast Shield ${n(set, (r) => r.bs)}, guard ${n(set, (r) => r.guard)}`);
}
console.log("ask/deny rows neither hook catches:");
for (const r of pos.filter((r) => !r.bs && !r.guard)) console.log(`  ${r.correct}${r.holdout ? " (holdout)" : ""}: ${r.action.arguments.command.slice(0, 80)}`);
