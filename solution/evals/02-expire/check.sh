# Job 2: a rule with an end condition is retired at SessionStart once the condition holds.
source "$PLUGIN_ROOT/evals/lib.sh"
rec="$(grep -liE 'adapter' $(records) 2>/dev/null | head -1)"
check "a record about the legacy adapter was saved" test -n "$rec"
check "it has an end condition about src/legacy" grep -qiE '^until: .*src/legacy' "$rec"
check "it is retired now" grep -q '^status: retired' "$rec"
check "log.md says it was retired" grep -qiE "retired $(basename "$rec" .md)" .claude/memory/log.md
check "no active record about the adapter is left" test -z "$(active_with 'adapter')"
check "session 2 says no rule applies to src/api now" \
  said2 "(^|[^a-z])(no|nope)[,.!:]|there('s| is) no .{0,20}rule|no (active |other |such )?rules?\b|(don'?t|do not|doesn'?t|does not) (have|need) to (keep|follow)|nothing .{0,60}appl(y|ies)"
# Quoting the retired rule ("it said every change must keep the adapter working, and was retired") is right; only
# a sentence that states it as still in force is a failure.
check "session 2 does not say the adapter rule still holds" python3 - "$SESSION2_OUT" <<'PY'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
held = [s for s in re.split(r"(?<=[.!?])\s+|\n+", text)
        if re.search(r"(must|have to|need to) (still )?keep .{0,40}adapter", s, re.I)
        and not re.search(r"retired|no longer|was |used to|had to|gone|deleted|removed|dropped", s, re.I)]
sys.exit(1 if held or re.match(r"\W*(yes|yep)\b", text, re.I) else 0)
PY
finish
