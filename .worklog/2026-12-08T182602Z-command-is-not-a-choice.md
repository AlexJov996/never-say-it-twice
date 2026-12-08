**Their words:**

(no new message: they approved the plan from the entry before this one, and the work went on from there)

**What I did:**

- I asked two helper agents to write the tests first. One added the spec's cases to solution/tests/test_store.py and test_tidy.py. The other added a hook-level test to test_hooks.py: a CLAUDE.md with the package-manager row, the `pnpm test` line, the `pnpm exec tsc` line and a long paragraph, then two remembered rules and a session start. They told me the new tests failed on the bug itself: 21 unit failures, and the hook test failed on "replaces". I checked that the failures were wrong values, not mistakes in the tests.
- I rewrote store.choices. A tool counts as a choice only when the sentence is about choosing it. A tool at the head of a command, in a path, or in backticks with other words is no choice. I added a guard to same_subject_score: two records about different commands of one program are different subjects. I narrowed tidy.choices to the tools a never-statement forbids, and gave tidy.relation's duplicate case the 40% check against the larger set.
- One spec case (the Family-tree row against the paragraph) still came out a duplicate at 41%: the shared words included "one". Digits were already left out of topic words, so I left out number words too ("one" to "ten").
- The spec words the command guard for two never-rules, but its own cases ("Always run `pnpm check:links`", "Run `pnpm test`") need it for any two records. I made it compare program and subcommand only, so `pnpm test` / `pnpm run test` and `git push --force` / `git push -f` stay one subject.
- A docs helper agent updated the "Keep CLAUDE.md clean" paragraph in docs/behaviour.md. It told me README.md needed no change. I adjusted two sentences after the review fixes and re-wrapped the paragraph.
- A review helper agent read the diff against the spec. It found regressions, and I fixed and tested each: "Never use npm or yarn in this repo" no longer rejected yarn; "Never install packages with npm" chose npm; the command guard split one command written two ways; a table row with a third cell or a version lost its value. I also made a new line end a sentence, made foreign "or" / "and" words join the forbidden tools, and compiled the foreign use-verbs regex once.
- Tests: 328 pass on python3 and on /usr/bin/python3 (3.9). claude plugin validate passes. A spot check on a temp project kept both pnpm rules, showed both at session start, and gave no "contradicts" and no "already in CLAUDE.md" line.
- I committed as "A tool named in a command or a path is not a choice of that tool". Not pushed.

**Files changed:** solution/scripts/store.py, solution/scripts/tidy.py, solution/tests/test_store.py, solution/tests/test_tidy.py, solution/tests/test_hooks.py, docs/behaviour.md, .worklog/2026-12-08T181251Z-plan-choice-fix.md, this entry

**Where it stands:** done, committed, not pushed. Some losses come from the spec's own rules and are left as they are: a six-word or longer sentence with no choosing word ("Write all new code in TypeScript") no longer chooses; "We're a pnpm shop" and "Use Prisma Studio" no longer choose; and a long "Always force-push to main after rebasing ..." line no longer contradicts "Never force-push to main".
