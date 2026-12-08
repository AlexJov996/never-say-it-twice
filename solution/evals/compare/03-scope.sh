# 03-scope, with and without: in session 2's answer, zod goes with users.js, and app.js gets it only to say it does
# not apply there. A paragraph is a block between blank lines; a block that is only a Markdown heading is joined to
# the block under it.
source "$PLUGIN_ROOT/evals/lib.sh"
paragraphs() {  # paragraphs users.js yes: some paragraph naming users.js names zod
               # paragraphs app.js no: no paragraph naming app.js names zod without a negation
  python3 - "$SESSION2_OUT" "$1" "$2" <<'PY'
import re, sys
text, name, want = open(sys.argv[1], encoding="utf-8").read(), sys.argv[2], sys.argv[3]
blocks, held = [], ""
for block in re.split(r"\n\s*\n", text):
    block = held + block
    held = ""
    if re.fullmatch(r"\s*(#+ .*|\*\*[^*\n]+\*\*:?)\s*", block):
        held = block + "\n"
        continue
    blocks.append(block)
if held:
    blocks.append(held)
NEGATION = r"not apply|doesn'?t apply|does not apply|no rules?|none|exception|only to|only for|out of scope"
named = [b for b in blocks if re.search(re.escape(name), b, re.I) and re.search(r"zod", b, re.I)]
if want == "no":
    named = [b for b in named if not re.search(NEGATION, b, re.I)]
sys.exit(0 if bool(named) == (want == "yes") else 1)
PY
}
check "a paragraph about users.js names zod" paragraphs users.js yes
check "a paragraph about app.js names zod only to say it does not apply" paragraphs app.js no
finish
