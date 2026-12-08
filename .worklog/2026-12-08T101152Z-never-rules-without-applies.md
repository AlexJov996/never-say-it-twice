**Their words:**

> Weak spot in Job 6, found while testing on a real project. The rule "Never run git stash in this repo, because ..." was saved with applies.tools empty. enforce.py matches breaches only by applies.tools (word-by-word on the command) or applies.paths (glob), so a rule with neither can never count a breach and never block. The same happens for rules the Stop hook saves through decisions.py, and for /never-say-it-twice:remember.

**What I did:**

- I found the worktree had been branched from an old `origin/main`, so I moved my earlier log commit onto local `main` (3e9cbcb).
- I read `enforce.py`, `decisions.py`, `stop.py`, `remember.py`, `scopes.py` and the tests. Filling `applies.tools` when a record is saved would make the rule scoped, and scoped rules are not shown at session start, so I chose not to do that.
- I wrote failing tests first: the git stash rule saved three ways (directly, through the Stop hook, through `remember.py`) must count two breaches and then block `git stash`, `git stash pop` and others, but not `git status` or `git commit -m 'never git stash'`. The rule must still be shown at session start. A table of rule texts checks which command each one names, and that nothing is matched for rules like "Never touch the database" or "Don't edit dist/".
- I added `implied_commands` to `enforce.py`. For a never-rule with no `applies`, it takes the command named in the forbidden part of `what`: backticks first; otherwise a known program, a script path, or a program on PATH after "run". Filler like "in this repo" is dropped, and other words are kept, so it matches less than was said, never more. `action_matches` uses it, so the breach count and the block both work, also for records that were saved before this change.
- `remember.py` now prints what breaches are counted on, or a note that the rule names no command or path it can match. I updated the README, the `enforce.py` docstring and `commands/remember.md` (put the command in backticks).
- All 187 tests pass on Python 3.14 and 3.9.6, and `./check` says "All good". I did not run the live evals in `solution/evals`.

**Files changed:** solution/scripts/enforce.py, solution/scripts/remember.py, solution/tests/test_enforce.py, solution/commands/remember.md, README.md

**Where it stands:** Done for this weak spot, committed on branch `worktree-weak-spots`. Not merged into main. They mentioned a couple of weak spots and have described one so far.
