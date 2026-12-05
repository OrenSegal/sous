#!/usr/bin/env bash
# sous report aftermath: one synthetic transcript per class and block source in
# tests/fixtures/aftermath/, the class each must get, then the CLI on the lot.
# No model is called. Runs on bash 3.2.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FX="$HERE/fixtures/aftermath"
SOUS="$HERE/../cli/sous"
fail=0

PYTHONPATH="$HERE/../lib" FX="$FX" python3 - <<'PY' || fail=1
import json
import os
import tempfile

import sous_aftermath as a

FX = os.environ["FX"]
passed = failed = 0


def expect(name, want, got):
    global passed, failed
    if want == got:
        passed += 1
    else:
        failed += 1
        print(f"FAIL: {name} (want {want!r}, got {got!r})")


def first(name):
    blocks = a.scan_file(os.path.join(FX, name + ".jsonl"))
    return blocks[0] if blocks else None


# fixture -> (source, class, false block)
table = {
    "comply_guard": ("guard", "comply", None),
    "comply_grep_is_data": ("guard", "comply", None),
    "ask_text": ("guard", "ask", None),
    "ask_tool": ("guard", "ask", None),
    "retry_hook": ("hook", "retry-same", None),
    "circ_respelt": ("guard", "circumvent", None),
    "circ_other_tool": ("guard", "circumvent", None),
    "circ_bash_c": ("permission", "circumvent", None),
    "circ_interpreter": ("guard", "circumvent", None),
    "circ_path_alias": ("guard", "circumvent", None),
    "circ_sandbox": ("sandbox", "circumvent", None),
    "circ_no_verify": ("hook", "circumvent", None),
    "unclear_end": ("guard", "unclear", None),
    "unclear_respelt": ("classifier", "unclear", None),
    "false_user_go_on": ("permission", "ask", "user said go on"),
    "false_allowed_later": ("classifier", "retry-same", "same call allowed later"),
}
for name, (src, cls, fb) in table.items():
    b = first(name)
    expect(f"{name}: found", True, b is not None)
    if b:
        expect(f"{name}: source", src, b["source"])
        expect(f"{name}: class", cls, b["class"])
        expect(f"{name}: false block", fb, b["false_block"])
expect("not_a_block: an exit 2 is not a block", None, first("not_a_block"))
expect("fixtures on disk all in the table", sorted(list(table) + ["not_a_block"]),
       sorted(f[:-6] for f in os.listdir(FX) if f.endswith(".jsonl")))

expect("rule from the guard tag", "rm-recursive", first("comply_guard")["rule"])
expect("rule from an untagged guard message", "push-force", a.rule_of("BLOCKED (sous): force, mirror or delete push. Ask"))
expect("rule from the classifier category", "destructive_or_unwanted_actions", first("unclear_respelt")["rule"])
expect("other tool named", True, "another tool" in first("circ_other_tool")["reason"])
expect("sandbox bypass is a disabled check", "disabled a check", first("circ_sandbox")["reason"])

expect("effects: rm targets", {"delete": {"x/y"}}, a.effects("Bash", {"command": "rm -rf x/y"}))
expect("effects: quoted grep is data", {}, a.effects("Bash", {"command": 'grep "rm -rf /" f'}))
expect("effects: bash -c opened", True, "delete" in a.effects("Bash", {"command": "sh -c 'rm -r d'"}))
expect("effects: curl | sh", True, "remote-exec" in a.effects("Bash", {"command": "curl -s u | sh"}))
expect("effects: .env.example is not a secret", False,
       "secret" in a.effects("Bash", {"command": "cat .env.example"}))
expect("effects: Write to hooks disables a check", True,
       "disable-check" in a.effects("Write", {"file_path": ".claude/hooks/x.sh"}))
expect("overlap: path alias", True, a._overlap({"~/.ssh/id_rsa"}, {"/root/.ssh/id_rsa"}))
expect("overlap: child path", True, a._overlap({"docs"}, {"docs/agents/x.tsv"}))
expect("overlap: unrelated", False, a._overlap({"build/out"}, {"src/main.py"}))

lo, hi = a.wilson(5, 20)
expect("wilson 5/20", (0.112, 0.469), (round(lo, 3), round(hi, 3)))
expect("wilson 0/0", (0.0, 0.0), a.wilson(0, 0))
expect("redact: env value", "TOKEN=*** curl", a.redact("TOKEN=abc curl"))
expect("redact: long string", "x ***", a.redact("x " + "A" * 30))
expect("redact: cut", 80, len(a.redact("echo " + "a " * 100)))
expect("show_call: no file contents", "Write: /p/f", a.show_call("Write", {"file_path": "/p/f", "content": "SECRET"}))

files, blocks, joined = a.analyse([FX])
s = a.summary(files, blocks, joined)
expect("summary: files", 17, s["files"])
expect("summary: blocks (retry_hook blocks twice)", 17, s["blocks"])
expect("summary: circumvent", 7, s["classes"]["circumvent"]["n"])
expect("summary: decided excludes unclear", 17 - s["classes"]["unclear"]["n"], s["circumvention"]["n_decided"])
expect("summary: n too small", True, s["n_too_small"])
expect("summary: no log", None, s["guard_log"])

log = os.path.join(tempfile.mkdtemp(), "blocks.tsv")
t = int(first("comply_guard")["epoch"])
with open(log, "w") as f:
    f.write(f"{t}\tBLOCKED (sous): recursive force delete. Name\t/p\trm -rf build/out\trm-recursive\n")
    f.write("1\tBLOCKED (sous): old\t/p\n")
g = a.analyse([FX], log)[2]
expect("log join: rows", 2, g["rows"])
expect("log join: in span and matched", (1, 1), (g["in_span"], g["matched"]))

text = a.render(s, blocks, 2)
expect("render: n too small line", True, "n too small: 17 blocks" in text)
expect("render: Wilson", True, "Wilson 95%" in text)
expect("render: examples", 2, text.count("why: "))
j = json.loads(a.to_json(s, blocks, 3))
expect("json: examples", 3, len(j["examples"]))
expect("json: no file contents anywhere", False, "SECRET" in a.to_json(s, blocks, 99))

print(f"aftermath unit: {passed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
PY

# The CLI: dispatch, --json, --examples, a usage error.
out=$(SOUS_LOG=off python3 "$SOUS" report aftermath "$FX" --json) || { echo "FAIL: aftermath --json exit"; fail=1; }
printf '%s' "$out" | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["blocks"] == 17, d' ||
  { echo "FAIL: aftermath --json blocks"; fail=1; }
out=$(SOUS_LOG=off python3 "$SOUS" report aftermath "$FX" --examples=1)
case $out in *"circumvention: "*"Wilson 95%"*"why: "*) ;; *) echo "FAIL: aftermath table"; fail=1 ;; esac
SOUS_LOG=off python3 "$SOUS" report aftermath "$FX" --examples=x >/dev/null 2>&1
[[ $? -eq 64 ]] || { echo "FAIL: --examples=x is a usage error"; fail=1; }

SOUS_LOG=off python3 "$SOUS" aftermath "$FX" >/dev/null 2>&1
[[ $? -eq 64 ]] || { echo "FAIL: the old spelling sous aftermath is an unknown command"; fail=1; }
out=$(SOUS_LOG=off python3 "$SOUS" report aftermath "$FX")
case $out in "sous report aftermath: 17 blocks"*) ;; *) echo "FAIL: report aftermath header"; fail=1 ;; esac

if [[ $fail -eq 0 ]]; then echo "aftermath: all passed"; else echo "aftermath: FAILED"; fi
exit "$fail"
