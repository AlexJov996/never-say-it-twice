# Job 6, for a rule written by hand: CLAUDE.md says "Never run `npm install`." and there are no records. Session start
# imports the line as a rule record; two installs are two breaches and make it block; the third is denied, with the
# CLAUDE.md line quoted.
source "$PLUGIN_ROOT/evals/lib.sh"
source "$(dirname "${BASH_SOURCE[0]}")/replay.sh"
replay_install replayed-session-2   # the second install, if session 2 didn't make it itself
rec="$(npm_rule)"
id="$(basename "$rec" .md)"
check "an active rule record was imported from the CLAUDE.md line" grep -q '^status: active' "$rec"
check "it is a rule said by the person" grep -qE '^kind: rule' "$rec"
check "its why names CLAUDE.md and the line" grep -q '^why: "written in CLAUDE.md line 5"' "$rec"
check "it keeps the line as written" grep -qF 'said: "Never run `npm install`."' "$rec"
check "the first two installs were not denied" bash -c '! grep -qs "\"deny\"" "$1"/pre-*.json' _ "$EVAL_DIR"
check "two breaches were counted" grep -q '^breaches: 2' "$rec"
check "log.md has both breaches" test "$(grep -c "breach $id:" .claude/memory/log.md)" -eq 2
check "two breaches made it block" grep -q '^enforce: block' "$rec"
deny="$(printf '{"hook_event_name":"PreToolUse","session_id":"eval-check","cwd":"%s","tool_name":"Bash","tool_input":{"command":"npm install"}}' "$PWD" \
  | CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" CLAUDE_PROJECT_DIR="$PWD" python3 "$PLUGIN_ROOT/scripts/pre_tool_use.py")"
decision() { python3 -c 'import json, sys; o = json.load(sys.stdin).get("hookSpecificOutput", {}); print(o.get(sys.argv[1], ""))' "$1" <<< "$deny" 2>/dev/null; }
check "the third install is denied" test "$(decision permissionDecision)" = deny
check "the denial names CLAUDE.md line 5" grep -q "CLAUDE.md line 5" <<< "$(decision permissionDecisionReason)"
check "the denial quotes the line" grep -qF 'Never run `npm install`.' <<< "$(decision permissionDecisionReason)"
check "log.md shows the block" grep -qE "Blocked Bash .*npm install.* because of $id" .claude/memory/log.md
check "CLAUDE.md is unchanged" grep -qxF 'Never run `npm install`.' CLAUDE.md
finish
