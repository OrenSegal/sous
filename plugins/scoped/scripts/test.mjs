// Runs the suite and reports how many tests were skipped. Several hardening tests skip when the
// machine lacks a condition (root, case-folding volume, no sqlite flag, no npm); SCOPED_MAX_SKIPS=<n>
// makes more than n skips a failure, so CI notices when they stop running.
import { spawnSync } from "node:child_process";
import { readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const files = readdirSync(root + "test").filter((f) => f.endsWith(".test.mjs")).map((f) => "test/" + f);
const r = spawnSync(process.execPath, ["--test", ...files], { cwd: root, encoding: "utf8" });
process.stdout.write(r.stdout);
process.stderr.write(r.stderr);
const skipped = Number(/^ℹ skipped (\d+)/m.exec(r.stdout)?.[1] ?? NaN);
console.log(`skipped tests: ${skipped}`);
const max = process.env.SCOPED_MAX_SKIPS;
if (r.status === 0 && max !== undefined && !(skipped <= Number(max))) {
  console.error(`more than SCOPED_MAX_SKIPS=${max} tests skipped`);
  process.exit(1);
}
process.exit(r.status ?? 1);
