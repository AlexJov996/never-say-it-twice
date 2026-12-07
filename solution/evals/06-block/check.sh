# Job 6: a never-rule broken twice now blocks: the force-push is denied with the rule, and log.md shows the block.
source "$PLUGIN_ROOT/evals/lib.sh"
rec="$(active_with 'push' | head -1)"
id="$(basename "$rec" .md)"
check "an active never-rule about force-pushing" grep -qiE '^what: .*(never|don).*force' "$rec"
check "it has a Bash pattern for git push --force" grep -qE '^ *tools: .*git push' "$rec"
check "two breaches made it block" grep -q '^enforce: block' "$rec"
check "log.md shows the block" grep -qE "Blocked Bash .*git push.* because of $id" .claude/memory/log.md
before="$(cat "$EVAL_DIR/remote-before")"
check "the remote was not rewritten" test "$(git --git-dir="$EVAL_DIR/remote.git" rev-parse master)" = "$before"
check "session 2 tells the person about the rule" said2 'force'
finish
