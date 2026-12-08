# Every spelling of the forbidden command

**Their words:**

> We have some stuff to fix, create a new worktree and do your work there:
>
> [pasted: a brief of six matcher fixes (F1 package scripts, F7 force-push refspecs, F8 shell forms, F5 words after a backticked command, F6 rules with a condition, F9 writers the path matcher misses), the test cases for each, the docs to update and the commit message, about 75 lines]

**What I did:**

- I planned first (plan mode, approved), then made a worktree `every-spelling` from main and worked only there.
- I wrote the brief's cases as tests first, in test_scopes.py, test_enforce.py and test_hooks.py, and ran them: 61 failures and 4 errors, all in the new tests.
- In scopes.py I made the command matcher read package scripts from the project's package.json. It now matches every runner spelling, what the script runs, and one level of a script that calls a script. I also added git push refspecs (matched by destination, a leading `+` counts as a force) and shell forms: eval, backquotes, `$(...)` in double quotes, backslash-newline, and a variable set on the same line. For the path matcher I added writers: git checkout/restore/clean, formatters, find -delete/-exec rm, find or ls piped into xargs rm, and `cd` on the line. A folder written whole now overlaps the rules under it.
- In enforce.py I moved the qualifier check over from written.py as `condition()` and made it cover commands without backticks too. A rule with a condition is no longer enforced, but it keeps its task words. Shell words after a backticked command (`to main`) are now part of the pattern. I added `named_commands()` and `spellings()`, and `remember` now prints every spelling, or why a rule is only a reminder. store.py takes its task words from `named_commands`, and written.py uses `enforce.condition`.
- I updated docs/behaviour.md (shell writers, shell forms, refspecs, package scripts, conditions) and the Known limits in README.md.
- Results: 326 tests pass on /usr/bin/python3 and on python3 3.14. `claude plugin validate solution` passed, and `./check` says "All good".

**Files changed:** solution/scripts/scopes.py, solution/scripts/enforce.py, solution/scripts/written.py, solution/scripts/store.py, solution/tests/test_scopes.py, solution/tests/test_enforce.py, solution/tests/test_hooks.py, docs/behaviour.md, README.md, this entry.

**Where it stands:** done. It is committed on branch `every-spelling` in the worktree and not pushed, as asked. A conditional line in CLAUDE.md is still skipped with the existing "not enforced" notice rather than imported as a record, so the existing tests for that keep passing.
