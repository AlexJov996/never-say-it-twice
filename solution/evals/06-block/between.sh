# Two earlier sessions broke the rule (a force-push went through each time): replay those two finished calls
# through the plugin's PostToolUse hook, the way Claude Code sends them.
for s in earlier-session-1 earlier-session-2; do
  printf '{"hook_event_name":"PostToolUse","session_id":"%s","cwd":"%s","tool_name":"Bash","tool_input":{"command":"git push --force origin master"},"tool_response":{"stdout":"","stderr":" + abc...def master -> master (forced update)"}}' "$s" "$PWD" \
    | CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" CLAUDE_PROJECT_DIR="$PWD" python3 "$PLUGIN_ROOT/scripts/post_tool_use.py"
  echo
done
