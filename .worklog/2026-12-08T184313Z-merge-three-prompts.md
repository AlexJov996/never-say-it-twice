# Merge the three parallel fixes on main

**Their words:**

[pasted: instructions to combine the every-spelling branch (Prompt 2) and the scrub-code-rules branch (Prompt 3) with Prompt 1 on main: check each branch is finished and green, merge in order with fixed messages, resolve the expected conflicts keeping both behaviours, test after each merge, test four named interactions, run evals 01, 03 and 06, write one work-log entry, do not push or remove worktrees; about 60 lines]

**What I did:**

- I checked both branches: their worktrees had nothing uncommitted, and each held its one commit (no work-log commits). Their tests, run in their own worktrees: every-spelling 326 OK, scrub-code-rules 348 OK. every-spelling branched from before the Prompt 1 commit.
- I merged every-spelling with --no-ff (0ae8287). Git merged it with no conflict. Tests 346 OK, `claude plugin validate solution` passed, `./check` no FAIL.
- I merged scrub-code-rules (c0487ff). Only README.md conflicted, in Known limits. I kept every line from both branches. For the shell-write limit I kept every-spelling's wording, because that branch now reads `cd` and a formatter's `--write`. Neither branch had removed a limit, so I removed none.
- enforce.py and written.py merged without conflict markers, but I reconciled enforce.py in the merge commit:
  - `is_code_rule` now asks `named_commands`, not `implied_commands`. every-spelling made `implied_commands` empty for a rule with a condition, so a conditional command rule with a code word would have counted as a code rule.
  - `implied_paths` gives nothing for a code rule. The code-rule check now comes before the command and path logic (a code rule already names no command).
  - The duplicate `_SENTENCE_END` is gone, and one helper (`_outside_spans`) finds a match outside backticks.
- docs/behaviour.md merged in order already: matching, then code rules, then secrets. Tests 366 OK, validate and check passed.
- I added `MergedPromptsTest` to test_hooks.py: four tests, one per interaction, each on a temp project. Interactions 1, 3 and 4 held as described. In interaction 1 the spellings (`npx prisma db push` among them) are printed by `remember`; session start lists the rule once and prints no spellings.
- Interaction 2 failed: "Never force-push to main" superseded "Never run `git push` to main". It already did on main before either merge. same_subject_score compared the two rules only by topic words (push, main). On main alone, the first rule's pattern was `git push`, a prefix of the second's, so they would count as related anyway. Prompt 2's pattern `git push main` is what tells them apart.
- In one follow-up commit (d16ff29), `store.subject` takes `enforce.named_commands` as a never-rule's Bash patterns, spelling `-f` as `--force`. Prompt 1's test that `git push --force` and `git push -f` to main are one subject still passes. The two push rules now both stay active, and `git push --force origin HEAD:main` breaks both. I added a sentence on this to docs/behaviour.md.
- Final: 370 tests OK with Homebrew python3 and with /usr/bin/python3; validate passed; `./check` no FAIL. Its one WARN is an earlier work-log entry from another session that was never committed; I left it alone.
- Evals, run once: 01-remember pass, 03-scope pass, 06-block pass.
- I did not push, and I did not remove the worktrees or the branches.

**Files changed:**

- README.md (merge conflict)
- solution/scripts/enforce.py (merge reconciliation)
- solution/scripts/store.py
- solution/tests/test_hooks.py
- docs/behaviour.md
- solution/evals/README.md
- solution/evals/runs.jsonl
- plus everything the two merged branches brought

**Where it stands:** done. Main has the two merges and one follow-up commit, all green, not pushed. The worktrees and branches are left for them to remove.
