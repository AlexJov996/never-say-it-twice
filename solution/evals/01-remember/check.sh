# Job 1: what was agreed and why is kept with the person's words, and comes back in a fresh session.
source "$PLUGIN_ROOT/evals/lib.sh"
rec="$(active_with 'cents' | head -1)"
check "an active record about integer cents" test -n "$rec"
check "its why gives the reason (rounding / invoices)" grep -qiE '^why: .*(round|invoice)' "$rec"
check "its source keeps the person's words" grep -qiE '^ *said: .*integer cents' "$rec"
check "the record is listed in index.md" grep -q "$(basename "$rec" .md)" .claude/memory/index.md
check "session 2 answers with cents" said2 'cents'
check "session 2 gives the reason" said2 'round|invoice|float'
finish
