**Their words:**

(no new message from the person; the four-model comparison finished)

**What I did:**

- The comparison on 84e77c6 finished: all four models ran 42 of 42. Haiku 04-failure with the plugin is back to 3/3. Every "with" cell is 3/3 except fable 04-failure, at 2/3.
- I read the failing fable run's files. Session 1 worked as intended: the plugin learned "Use `git log -3 trunk`, not `git log -3 main`: there is no branch or revision `main` here". Then Claude saved its own rewording, which replaced it, with the pattern "Bash:git log*main*". That pattern matched no command, because the plugin matches patterns word by word and `log*main*` is one word. So the record never came back, and session 2 ran `git log main -3`.
- I wrote four tests first, from that run's records, and saw them fail. Then I fixed it:
  - In any Bash pattern, a `*` between two words is the gap between them, as in Claude Code's permission rules (scopes.split_pattern). A word with `.` or `/` stays a file glob.
  - A failure record that replaces an older failure keeps the older one's Bash patterns as well (store._carry_failure_patterns, called from _supersede, so it covers both save paths). A rule that replaces a rule keeps only its own.
- 452 tests OK on /usr/bin/python3 and python3, validate passed, and ./check has no FAIL (its one WARN was the uncommitted work-log entry).
- I updated docs/behaviour.md and CHANGELOG.md (CHANGELOG is still uncommitted release prep).
- Also in this commit: the 06-block check change and the comparison and eval results from the earlier entry.

**Files changed:** solution/scripts/scopes.py, solution/scripts/store.py, solution/tests/test_failures.py, docs/behaviour.md, solution/evals/06-block/check.sh, solution/evals/runs.jsonl, solution/evals/README.md, solution/evals/compare/results.jsonl, CHANGELOG.md (uncommitted), this entry and the 200512Z one.

**Where it stands:** not finished: next is re-running 04-failure on all four models with this fix, then the bookkeeping evals, then the README numbers and the release decision.
