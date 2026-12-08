**Their words:**

We have a lot of issues to fix that I found while testing lets plan on fixing this, spin up separate agents when possible: 

[pasted: bug report and fix spec for store.py / tidy.py (a tool named in a command or a path counted as a choice of that tool), with the test cases to write first, about 50 lines]

**What I did:**

- I read store.choices, store.same_subject_score, tidy.choices, tidy.relation and session_start.in_claude_md_lines, and the existing tests.
- I ran same_subject_score on the spec's cases against the current code: all scored 0.9. I worked out that once choices is fixed, "Never run `pnpm db:push`" against "Always run `pnpm check:links`" would still score 0.67 on shared topic words. So the command guard has to cover any two records that name different commands, not only two never-rules.
- I wrote a plan (tests first by two helper agents, the fix by me, docs by a helper agent, then one review agent, then a commit). The person approved it.
- This entry is written after the plan was approved: plan mode only let me write the plan file.

**Files changed:** none (the plan file sits outside the repo).

**Where it stands:** plan approved; the work starts next.
