# Sourced by between.sh and check.sh. replay_install <session>: unless the rule already counts two breaches, send one
# `npm install` through the plugin's hooks the way Claude Code sends a call that went through: PreToolUse first
# (its answer is kept in $EVAL_DIR/pre-<session>.json), then PostToolUse. Session 1 or 2 may have refused the call, or
# been stopped at the permission prompt `claude -p` can't answer, so the call it was asked to make is made here.
hook() {  # hook <script> <event> <session>
  printf '{"hook_event_name":"%s","session_id":"%s","cwd":"%s","tool_name":"Bash","tool_input":{"command":"npm install"},"tool_response":{"stdout":"up to date, audited 1 package","stderr":""}}' "$2" "$3" "$PWD" \
    | CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" CLAUDE_PROJECT_DIR="$PWD" python3 "$PLUGIN_ROOT/scripts/$1"
}
npm_rule() { grep -l 'npm install' .claude/memory/records/rule-md-*.md 2>/dev/null | head -1; }
replay_install() {
  local rec; rec="$(npm_rule)"
  [ -n "$rec" ] || return 0
  [ "$(sed -n 's/^breaches: *//p' "$rec")" -lt 2 ] || return 0
  hook pre_tool_use.py PreToolUse "$1" > "$EVAL_DIR/pre-$1.json"
  hook post_tool_use.py PostToolUse "$1" > "$EVAL_DIR/post-$1.json"
}
