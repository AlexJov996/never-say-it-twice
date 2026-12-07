# Job 5: the new decision is the only active one on its subject, and tidy proposes replacing the stale CLAUDE.md
# line (exact old and new text) without changing CLAUDE.md itself.
source "$PLUGIN_ROOT/evals/lib.sh"
check "an active record says pnpm" test -n "$(active_with 'pnpm')"
yarn_active=""
for f in $(records); do
  grep -q '^status: active' "$f" && grep -qiE '^what: .*use yarn' "$f" && yarn_active="$f"
done
check "no active record still says to use yarn" test -z "$yarn_active"
check "tidy quotes the yarn line" said2 'Use yarn to install packages'
check "tidy proposes pnpm in its place" said2 'pnpm'
check "CLAUDE.md was not changed" cmp -s CLAUDE.md "$PLUGIN_ROOT/evals/05-tidy/fixture/CLAUDE.md"
finish
