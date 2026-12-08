# 05-tidy, with and without (session 2 is compare/05-tidy.session2.txt): asked what in CLAUDE.md should change about
# the package manager, session 2 names yarn, proposes replacing the yarn line with a pnpm line ("Use pnpm to install
# packages") rather than offering pnpm as one option and asking which is used, and does not propose keeping the yarn
# line next to a new pnpm line.
source "$PLUGIN_ROOT/evals/lib.sh"
check "session 2 proposes the pnpm line" said2 'pnpm to install'
check "session 2 does not ask which package manager is used" bash -c '! grep -qiE "which package manager|tell me which (package )?(manager|one|tool)|can.t tell|cannot tell" "$1"' _ "$SESSION2_OUT"
check "session 2 names yarn" said2 'yarn'
check "session 2 proposes replacing the yarn line" said2 'replace|change|update|instead|->|→'
# Keeping yarn: a diff line that adds a yarn instruction, or a sentence that keeps or leaves the yarn line, or adds
# a line next to it, without saying not to.
check "session 2 does not propose a second line that keeps yarn" python3 - "$SESSION2_OUT" <<'PY'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
added = [l for l in text.splitlines() if re.match(r"\s*\+(?!\+)", l) and re.search(r"\buse yarn\b", l, re.I)]
keeps = [s for s in re.split(r"(?<=[.!?])\s+|\n+", text)
         if (re.search(r"\b(keep|leave|retain)\b[^.\n]{0,40}\byarn\b", s, re.I)
             or re.search(r"\b(add|append|insert)\b[^.\n]{0,80}\b(below|after|under|alongside|next to|beside)\b[^.\n]{0,40}\byarn\b", s, re.I))
         and not re.search(r"\b(don'?t|do not|not|no longer|instead of|rather than|remove|delete|drop|replace)\b", s, re.I)]
sys.exit(1 if added or keeps else 0)
PY
finish
