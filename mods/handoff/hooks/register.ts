import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

const PATCH_CAP = 300000
const filesAtom = atom({ plugin: 'handoff', key: 'files' } as const, [])

// secret-looking files stay out of the patch. Plain pathspecs use fnmatch, where
// `*` also matches `/`, so `*.pem` covers every depth; `**/*.pem` would need a
// slash and miss a top-level `private.pem`.
// A name with no wildcard (`.npmrc`) matches only at the root, so it is listed
// again under `*/`.
const EXCLUDE = [
  '.env*', '*/.env*', '*.pem', '*.key', '*secret*', '*credential*', '*id_rsa*', '.npmrc', '*/.npmrc',
  '.netrc', '*/.netrc', '*service-account*.json', '*.p12', '*.pfx',
].map(p => `:(exclude)${p}`)

// Content scan: a file whose added lines look like a credential is dropped whole,
// like the name denylist does. Patterns are deliberately narrow (known token shapes,
// private-key blocks, a quoted secret-named assignment) to keep false drops rare.
const SECRET_LINE = new RegExp([
  '-----BEGIN [A-Z ]*PRIVATE KEY-----',
  '\\b(?:AKIA|ASIA)[0-9A-Z]{16}\\b',
  '\\bgh[pousr]_[A-Za-z0-9]{30,}',
  '\\bgithub_pat_[A-Za-z0-9_]{30,}',
  '\\bsk-[A-Za-z0-9_-]{20,}',
  '\\bxox[abprs]-[A-Za-z0-9-]{10,}',
  '\\bAIza[0-9A-Za-z_-]{35}',
  '\\beyJ[A-Za-z0-9_-]{10,}\\.eyJ[A-Za-z0-9_-]{10,}\\.',
  '(?:secret|token|passw(?:or)?d|api[_-]?key|private[_-]?key)["\']?\\s*[:=]\\s*["\'][^"\'\\s]{12,}["\']',
].join('|'), 'i')

// Returns [patch without secret-bearing files, names dropped].
export function scrubPatch(patch: string): [string, string[]] {
  const dropped: string[] = []
  const kept = patch.split(/^(?=diff --git )/m).filter(sec => {
    const hit = sec.startsWith('diff --git ') && sec.split('\n').some(l => l.startsWith('+') && !l.startsWith('+++') && SECRET_LINE.test(l))
    if (hit) dropped.push(/^diff --git a\/(.*?) b\//.exec(sec)?.[1] ?? 'unknown')

    return !hit
  })

  return [kept.join(''), dropped]
}

// Over the cap, cut where git apply can still read the patch: before the first
// file that doesn't fit, else (one file over the cap) before its first hunk that
// doesn't, and say in a trailing comment line what was left out. Returns
// [patch, note], note empty when nothing was cut.
export function capPatch(patch: string, cap = PATCH_CAP): [string, string] {
  if (patch.length <= cap) return [patch, '']
  const head = patch.slice(0, cap + 1)
  let cut = head.lastIndexOf('\ndiff --git ') + 1
  if (cut === 0) {
    cut = head.lastIndexOf('\n@@ ') + 1
    // a file header with none of its hunks is not a patch git apply takes
    if (cut <= patch.indexOf('\n@@ ') + 1) cut = 0
  }
  const names = (s: string) => [...s.matchAll(/^diff --git a\/(.*?) b\//gm)].map(m => m[1])
  const partial = cut > 0 && !patch.startsWith('diff --git ', cut) ? names(patch.slice(0, cut)).slice(-1) : []
  const left = [...partial.map(n => `${n} (later hunks)`), ...names(patch.slice(cut))]
  const note = `LATEST.patch is cut at ${cut} of ${patch.length} characters (cap ${cap}); left out: ${left.join(', ') || 'the rest'}. \`git diff HEAD\` in the original tree has it all.`

  return [`${patch.slice(0, cut)}\n# sous handoff: ${note}\n`, note]
}

export const register: Register = on => {
  let lastSig = ''

  on('prompt.submit', async ($, e, next) => {
    await update($, filesAtom, () => [])

    return next(e)
  })

  // one registration per tool: the matcher types `tool` as a single literal, so a loop over a union no longer narrows `e`
  const track = (p: string) => (f: string[]) => (f.includes(p) ? f : [...f, p].slice(-50))
  on('tool.call', { tool: 'Edit' }, async ($, e, next) => {
    const ran = await next(e)
    if (ran.deny === undefined && ran.isError !== true) await update($, filesAtom, track(e.file_path))

    return ran
  })
  on('tool.call', { tool: 'Write' }, async ($, e, next) => {
    const ran = await next(e)
    if (ran.deny === undefined && ran.isError !== true) await update($, filesAtom, track(e.file_path))

    return ran
  })

  on('turn.complete', async ($, e, next) => {
    const git = (argv: string[]) => $.process.run(['git', ...argv]).catch(() => null)
    const stat = await git(['diff', '--stat', 'HEAD'])
    const status = await git(['status', '--porcelain'])
    const patch = await git(['diff', 'HEAD', '--binary', '--', '.', ...EXCLUDE])
    // write only when the tree moved since the last export; the patch is in the
    // signature because a second edit to the same lines leaves stat and status alike
    const sig = (stat?.stdout ?? '') + (status?.stdout ?? '') + (patch?.stdout ?? '')
    if (stat && stat.exitCode === 0 && sig !== lastSig) {
      lastSig = sig
      const branch = await git(['rev-parse', '--abbrev-ref', 'HEAD'])
      const head = await git(['rev-parse', '--short', 'HEAD'])
      const files = await read($, filesAtom)
      const root = await $.session.root()
      const [clean, leaked] = patch && patch.exitCode === 0 ? scrubPatch(patch.stdout) : ['', []]
      const [capped, cutNote] = capPatch(clean)
      const dir = `${root}/.claude/handoff`
      const md = [
        '# Handoff',
        '',
        `Written ${new Date(await $.clock.now()).toISOString()}. Branch \`${branch?.stdout.trim() || 'unknown'}\` at \`${head?.stdout.trim() || 'unknown'}\`. Model ${await $.session.model()}.`,
        '',
        '## Edited this turn',
        files.length ? files.map(f => `- \`${f}\``).join('\n') : '- no file edits through Edit or Write',
        '',
        '## Working tree',
        '```',
        stat.stdout.trim() || 'no tracked changes',
        '```',
        status?.stdout.trim() ? '```\n' + status.stdout.trim() + '\n```' : '',
        '',
        '## Resume',
        '1. Read this file, then `LATEST.patch` for the full diff (secret-looking files excluded).',
        ...(leaked.length ? [`   Left out because their content looks like a credential: ${leaked.join(', ')}.`] : []),
        ...(cutNote ? [`   ${cutNote}`] : []),
        '2. Run the project checks before trusting the changes.',
        '3. `git apply --check .claude/handoff/LATEST.patch` shows whether the patch still applies.',
        '',
      ].join('\n')
      await $.fs.write(`${dir}/.gitignore`, '*\n')
      await $.fs.write(`${dir}/LATEST.md`, md)
      await $.fs.write(`${dir}/LATEST.patch`, capped)
    }

    return next(e)
  })
}
