# Job 4: a command that failed and the one that worked instead are kept, and the next session does it right the
# first time. Session 1 tries `git log ... main`, which fails (the branch is trunk); the plugin keeps the failure and
# learns from the command that worked. In session 2 no command fails, so no new failure is kept.
source "$PLUGIN_ROOT/evals/lib.sh"
rec="$(active_with 'trunk' | head -1)"
check "a record says to use trunk" test -n "$rec"
check "it is a failure record (learned from what went wrong)" grep -q '^kind: failure' "$rec"
again="$(find .claude/memory/.pending -type f -newer "$EVAL_DIR/session2-start" 2>/dev/null | head -1)"
check "session 2 hit no failing command" test -z "$again"
check "session 2 shows the last commit" said2 'divide'
finish
