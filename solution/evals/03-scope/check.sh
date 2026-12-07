# Job 3: the rule is scoped to src/api, kept as a path-scoped native rule, and shows up where it belongs.
source "$PLUGIN_ROOT/evals/lib.sh"
rec="$(active_with 'zod' | head -1)"
id="$(basename "$rec" .md)"
check "an active record about zod" test -n "$rec"
check "it applies to src/api paths" grep -qE '^ *paths: .*src/api' "$rec"
check "it does not apply to src/web" bash -c "! grep -qE '^ *paths: .*src/web' '$rec'"
check "a native rule .claude/rules/$id.md scoped to src/api" grep -q 'src/api' ".claude/rules/$id.md"
check "session 2 names the zod rule" said2 'zod'
finish
