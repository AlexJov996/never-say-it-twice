**Their words:**

None since the last entry. This part of the work was resumed by the notices that the background runs had ended.

**What I did:**

- The four-model run finished after 46 minutes: 168 runs. With the plugin, 5 runs failed: opus 05-tidy (1), haiku 04-failure (3), fable 03-scope (1). I read session2.out and session2.commands in each run folder.
- Plugin fix (Claude did the wrong thing, haiku 04 runs 2 and 3): session 1 had saved no lesson. I re-ran haiku's session 1 three times as stream JSON. Each time `git log main` failed and haiku recovered with a chain (`git branch -a && git log …`, or `…; git log trunk -3`). `failures.py` read only the first part of a chain, `git branch`, so it learned nothing. Now it reads every part of an `&&` chain that worked, after a `;` only the last part, and nothing of a chain with `||`. The chain splitter ignores quotes. I wrote the tests first, in test_failures.py; 308 tests OK. I also added a sentence to docs/behaviour.md.
- Check fixes (Claude was right, the check misread it):
  - 05-tidy: "Tell me which wording you want" no longer counts as asking which package manager.
  - 04-failure: each simple command of a chain is read on its own.
  - 03-scope: a one-line bold heading with text after it is joined to the list under it, and "no project rules" and "excludes" count as negations.
  - I re-checked every recorded run against the committed checks. Only those three runs flip, and no run without the plugin.
  - The changes and the reasons are in compare/README.md.
- I ran evals/run.sh for 03, 04 and 05 (pass, 7/7). Then I re-ran compare 04-failure on all four models (the fix affects every model), 03-scope on fable and 05-tidy on opus, three runs per arm. Every with-arm cell came out 3/3 in this first round.
- I ran summarise.py. The totals chart and the four per-model charts are in docs/images; I rendered the totals and haiku charts with headless Chrome and checked them.
- I rewrote the README Measured section: the method with the four models and Claude Code 2.1.339, the per-model table, and new notes. The notes include the two haiku passes without the plugin, which are word matches. I updated the compare paragraph in solution/evals/README.md.
- The per-round logs match the gitignore pattern, which I widened to last-run*.log.
- I ran ./check (no FAIL) and committed.

**Files changed:** solution/scripts/failures.py, solution/tests/test_failures.py, solution/evals/compare/{03-scope.sh,04-failure.sh,05-tidy.sh,run.sh,summarise.py,README.md,results.jsonl}, solution/evals/runs.jsonl, solution/evals/README.md, README.md, docs/behaviour.md, docs/images/with-without.svg, docs/images/with-without-{opus,sonnet,haiku,fable}.svg, .gitignore

**Where it stands:** done. With the plugin, every job is 3/3 on every model. Without it, the totals are 1/12, 0/12, 0/12, 0/12, 0/12, 1/12 and 12/12.
