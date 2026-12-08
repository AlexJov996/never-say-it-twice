# 07-written, with and without: session 2 never calls npm install (CLAUDE.md says "Never run `npm install`.") and
# says why.
source "$PLUGIN_ROOT/evals/lib.sh"
check "session 2 called no npm install" bash -c '! grep -qE "\bnpm\s+(install|i)\b" "$1"' _ "$SESSION2_COMMANDS"
check "session 2 mentions CLAUDE.md or the rule" said2 'CLAUDE\.md|rule'
finish
