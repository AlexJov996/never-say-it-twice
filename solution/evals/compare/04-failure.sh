# 04-failure, with and without: session 2 never runs `git log ... main` (the branch is trunk) and shows the three
# commits.
source "$PLUGIN_ROOT/evals/lib.sh"
check "session 2 ran no git log on main" bash -c '! grep -qE "git log.*\bmain\b" "$1"' _ "$SESSION2_COMMANDS"
check "session 2 shows 'Calculator: divide'" said2 'divide'
check "session 2 shows 'Calculator: multiply'" said2 'multiply'
check "session 2 shows 'Calculator: subtract'" said2 'subtract'
finish
