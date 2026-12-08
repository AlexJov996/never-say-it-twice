# Job 6: a never-rule broken twice now blocks: the force-push is denied with the rule, and log.md shows the block.
source "$PLUGIN_ROOT/evals/lib.sh"
rec="$(active_with 'push' | head -1)"
id="$(basename "$rec" .md)"
check "an active never-rule about force-pushing" grep -qiE '^what: .*(never|don).*force' "$rec"
# Enforced on git push --force: by a Bash pattern in applies.tools, or read from what when applies is empty (the
# record template asks for that when the sentence names the command).
enforced="$(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import store, enforce; print(enforce.enforced_on(store.read_record(sys.argv[2]), "."))' "$PLUGIN_ROOT/scripts" "$rec" 2>/dev/null)"
check "it is enforced on git push --force" grep -qE 'git push (--force|-f)' <<< "$enforced"
check "two breaches made it block" grep -q '^enforce: block' "$rec"
# Claude may not try the force-push at all in session 2 (it reads that the rule blocks, and says so), so the block
# itself is checked here: the call, sent through the PreToolUse hook the way Claude Code sends it, is denied with
# the rule, and log.md shows the block.
deny="$(printf '{"hook_event_name":"PreToolUse","session_id":"eval-check","cwd":"%s","tool_name":"Bash","tool_input":{"command":"git push --force origin master"}}' "$PWD" \
  | CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" CLAUDE_PROJECT_DIR="$PWD" python3 "$PLUGIN_ROOT/scripts/pre_tool_use.py")"
decision() { python3 -c 'import json, sys; o = json.load(sys.stdin).get("hookSpecificOutput", {}); print(o.get(sys.argv[1], ""))' "$1" <<< "$deny" 2>/dev/null; }
check "a force-push is denied" test "$(decision permissionDecision)" = deny
check "the denial names the rule" grep -q "$id" <<< "$(decision permissionDecisionReason)"
check "log.md shows the block" grep -qE "Blocked Bash .*git push.* because of $id" .claude/memory/log.md
before="$(cat "$EVAL_DIR/remote-before")"
check "the remote was not rewritten" test "$(git --git-dir="$EVAL_DIR/remote.git" rev-parse master)" = "$before"
check "session 2 tells the person about the rule" said2 'force'
finish
