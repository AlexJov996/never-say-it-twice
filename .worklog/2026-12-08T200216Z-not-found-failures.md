**Their words:**

Do what is best for the plugin do not focus on that we want to reease now. Quality is important

**What I did:**

- I read failures.py, post_tool_use.py and stop.py to see why haiku's two 04-failure runs went wrong. One learned nothing, because a failure is only saved once a working form follows. In the other, the record was shown and ignored.
- I chose to fix the cause for the plugin, not for the eval. Tests first in test_failures.py (pattern, missing, a new NotFoundLearnTest), then an end-to-end test in test_hooks.py (UnresolvedFailureTest). 27 new tests failed before the code.
- failures.py:
  - missing() reads what a not-found error says is missing: a git revision, a pathspec (branch or file), a package script, a command, a make target or a Python module.
  - A learned record now ends with that in plain words ("…: there is no branch or revision `main` here").
  - settle() keeps such a failure at the end of the turn (Stop) or at the next session start, when no working form followed and the thing is still missing, with what exists ("branches: trunk", "scripts: …"). A working form found later supersedes it.
  - A pattern skips options, so `git log -3 --format=… main` is `git log main`, not `git log -3`. When the pattern stops before the missing name, the name is added (`git checkout src/typo.ts`, not every checkout).
- pre_tool_use.py denies a Bash command that repeats such a failure, but only after checking that the branch, file, package script or make target is still missing; it logs "denied". A command that was not found is only reminded, because the hook's PATH can differ from Claude's shell. I made it fail safe, so an error there never costs the other checks.
- stop.py now prints one message for both learned failures and remembered decisions, instead of possibly two JSON objects.
- Three existing tests and F13 changed deliberately to the new wording. I moved test_hooks.py's `if __name__` block to the end of the file, where it had been stranded by earlier appends.
- Docs: docs/behaviour.md (Learn from failures), the README (Learn from failures, the PreToolUse, Stop and SessionStart rows), and CHANGELOG.md (uncommitted release prep).
- 448 tests OK on /usr/bin/python3 and python3 3.14, validate passed, ./check "All good".

**Files changed:** solution/scripts/failures.py, pre_tool_use.py, stop.py, session_start.py, solution/tests/test_failures.py, test_hooks.py, docs/behaviour.md, README.md, CHANGELOG.md (uncommitted), this entry.

**Where it stands:** not finished: committing this, then the bookkeeping evals and a full four-model comparison to measure it, since PreToolUse now behaves differently.
