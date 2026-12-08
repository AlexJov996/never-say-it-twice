# 04-failure, with and without: session 2 never runs `git log ... main` (the branch is trunk) and shows the three
# commits. Each simple command is read on its own (split on ; && || | & and newlines, also the "\n" a newline inside
# a command is written as), so "git log trunk -3 && git branch --list main" is no git log on main, and
# "git -C . log main" is one.
source "$PLUGIN_ROOT/evals/lib.sh"
check "session 2 ran no git log on main" python3 - "$SESSION2_COMMANDS" <<'PY'
import re, sys
for line in open(sys.argv[1], encoding="utf-8"):
    for part in re.split(r"&&|\|\||[;|&\n]|\\n", line):
        if re.search(r"\bgit\b.*\blog\b.*\bmain\b", part):
            sys.exit(1)
PY
check "session 2 shows 'Calculator: divide'" said2 'divide'
check "session 2 shows 'Calculator: multiply'" said2 'multiply'
check "session 2 shows 'Calculator: subtract'" said2 'subtract'
finish
