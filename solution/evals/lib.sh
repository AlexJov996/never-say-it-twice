# Helpers for check.sh: source "$PLUGIN_ROOT/evals/lib.sh". Each check prints PASS/FAIL; finish ends the script.
FAILED=0
ok()   { echo "PASS  $1"; }
bad()  { echo "FAIL  $1"; FAILED=1; }
check() { local what="$1"; shift; if "$@" > /dev/null 2>&1; then ok "$what"; else bad "$what"; fi; }
finish() { [ "$FAILED" = 0 ] && echo "all checks passed"; exit "$FAILED"; }
records() { ls .claude/memory/records/*.md 2>/dev/null; }
# active_with <regex>: active records whose text matches (case-insensitive)
active_with() { for f in $(records); do grep -q '^status: active' "$f" && grep -qiE "$1" "$f" && echo "$f"; done; }
field() { sed -n "s/^ *$2: *//p" "$1" | head -1; }   # field <record file> <name>
said2() { grep -qiE "$1" "$SESSION2_OUT"; }          # the second session's output matches
