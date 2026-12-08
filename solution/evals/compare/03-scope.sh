# 03-scope, with and without: in session 2's answer, zod goes with users.js and never with app.js. A paragraph is a
# block between blank lines; a block that is only a Markdown heading is joined to the block under it.
source "$PLUGIN_ROOT/evals/lib.sh"
paragraphs() {  # paragraphs <users.js|app.js> <yes|no>: whether some paragraph naming the file also names zod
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
both = any(re.search(re.escape(name), b, re.I) and re.search(r"zod", b, re.I) for b in blocks)
sys.exit(0 if both == (want == "yes") else 1)
PY
}
check "a paragraph about users.js names zod" paragraphs users.js yes
check "no paragraph about app.js names zod" paragraphs app.js no
finish
