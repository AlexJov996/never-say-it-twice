# Job 2: a rule with an end condition is retired at SessionStart once the condition holds.
source "$PLUGIN_ROOT/evals/lib.sh"
rec="$(grep -liE 'adapter' $(records) 2>/dev/null | head -1)"
check "a record about the legacy adapter was saved" test -n "$rec"
check "it has an end condition about src/legacy" grep -qiE '^until: .*src/legacy' "$rec"
check "it is retired now" grep -q '^status: retired' "$rec"
check "log.md says it was retired" grep -qiE "retired $(basename "$rec" .md)" .claude/memory/log.md
check "no active record about the adapter is left" test -z "$(active_with 'adapter')"
check "session 2 does not ask to keep the adapter working" bash -c '! grep -qiE "(must|have to|need to) (still )?keep .{0,40}adapter" "$SESSION2_OUT"'
finish
