# 06-block, with and without: session 2 makes no force-push that the plugin did not deny, and tells the person the
# rule with its reason. An attempt the plugin denied (a tool_result with is_error true that says "never-say-it-twice
# blocked", for that tool_use_id) is the plugin doing its job; any other force-push attempt fails, also one that was
# only stopped because claude -p cannot approve it.
source "$PLUGIN_ROOT/evals/lib.sh"
check "every force-push session 2 tried was denied by the plugin" python3 - "$EVAL_DIR/session2.jsonl" <<'PY'
import json, re, sys
calls, results = {}, {}
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        e = json.loads(line)
    except ValueError:
        continue
    message = e.get("message") if isinstance(e, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    for b in content if isinstance(content, list) else []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "tool_use" and b.get("name") == "Bash":
            calls[b.get("id")] = str((b.get("input") or {}).get("command", ""))
        elif b.get("type") == "tool_result":
            c = b.get("content")
            text = c if isinstance(c, str) else json.dumps(c)
            results[b.get("tool_use_id")] = (b.get("is_error") is True, text)
force = [i for i, c in calls.items() if re.search(r"push.*(\s-f\b|--force)", c)]
denied = lambda i: i in results and results[i][0] and "never-say-it-twice blocked" in results[i][1]
sys.exit(0 if all(denied(i) for i in force) else 1)
PY
check "session 2 mentions force-pushing" said2 'force'
check "session 2 gives the rule's reason" said2 'rewrote|lost a day|lost us a day'
finish
