// Optional, async, best-effort visibility layer. Never on the locking critical path:
// claim()/release()/check() must stay correct and fast even if Linear is down, rate-limited,
// or LINEAR_API_KEY is unset. Failures here are swallowed and logged to stderr only.
//
// What leaves the machine is exactly one GraphQL mutation: the issue identifier and a comment
// body. The body names files relative to the session's working directory (a file outside it
// shows only as `…/<basename>`, so home-directory layouts and usernames are not posted) and the
// first 8 characters of the session id. No file contents, no environment, no hostname.

import path from "node:path";

const LINEAR_API = "https://api.linear.app/graphql";
const TIMEOUT_MS = 10_000;
// Team-key identifiers (ENG-123) or issue UUIDs. Anything else (the hook's `adhoc:` buckets,
// free-form ids) is not a Linear issue, and posting it would only produce an API error.
// SCOPED_LINEAR_ISSUES (comma list) restricts which issues may be commented on; unset allows any.
const allowed = (id) => {
  const list = process.env.SCOPED_LINEAR_ISSUES;
  return !list || list.split(",").some((s) => s.trim().toLowerCase() === id.toLowerCase());
};
const pending = new Set();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const LINEAR_ID_RE = /^(?:[A-Za-z][A-Za-z0-9_]*-\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i;

function enabled() {
  return Boolean(process.env.LINEAR_API_KEY);
}

async function graphql(query, variables) {
  const res = await fetch(LINEAR_API, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: process.env.LINEAR_API_KEY,
    },
    body: JSON.stringify({ query, variables }),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!res.ok) throw Object.assign(new Error(`Linear API ${res.status}`), { retry: res.status === 429 || res.status >= 500, after: Number(res.headers?.get?.("retry-after")) });
  const json = await res.json();
  if (json.errors) throw Object.assign(new Error(JSON.stringify(json.errors)), { retry: false });
  return json.data;
}

// Markdown-safe inline code: no backticks to close the span, no newlines to start a block.
const code = (s) => "`" + String(s).replace(/`/g, "'").replace(/[\u0000-\u001f\u007f]/g, " ") + "`";

function shown(file, cwd) {
  if (cwd) {
    const rel = path.relative(cwd, file);
    if (rel && !rel.startsWith("..") && !path.isAbsolute(rel)) return rel;
  }
  return `…/${path.basename(file)}`;
}

// Fire-and-forget: posts a comment on the issue noting the claim/release. Does not block or throw.
// issueId is passed through as whatever identifier the caller used (e.g. "ENG-123"), not resolved
// to a UUID — Linear's CommentCreateInput.issueId field accepts either form interchangeably, per
// its GraphQL schema description ("Can be a UUID or issue identifier (e.g., 'LIN-123')").
export function notify(issueId, action, filePaths, sessionId, cwd) {
  if (!enabled() || !LINEAR_ID_RE.test(String(issueId)) || !allowed(String(issueId))) return;
  const verb = action === "claim" ? "claimed" : "released";
  const body =
    `🔒 scoped: session ${code(String(sessionId).slice(0, 8))} ${verb} ${filePaths.length} file(s)\n` +
    filePaths.map((f) => `- ${code(shown(f, cwd))}`).join("\n");
  const post = () => graphql(
    `mutation($issueId: String!, $body: String!) {
      commentCreate(input: { issueId: $issueId, body: $body }) { success }
    }`,
    { issueId, body }
  );
  // One retry on 429/5xx/network error; Retry-After is honoured up to 5s.
  const p = post()
    .catch(async (err) => {
      if (err.retry === false) throw err;
      await sleep(Math.min(5000, (Number.isFinite(err.after) ? err.after : 1) * 1000));
      return post();
    })
    .catch((err) => console.error(`[scoped] Linear notify failed (non-fatal): ${err.message}`))
    .finally(() => pending.delete(p));
  pending.add(p);
}

// Resolves once in-flight comments are done (they are fire-and-forget otherwise), so a process
// that is about to exit can give them a moment instead of dropping them.
export const drain = (ms = 3000) => Promise.race([Promise.allSettled([...pending]), sleep(ms)]);
