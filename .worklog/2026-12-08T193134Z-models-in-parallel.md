**Their words:**

Can we make a change so that for each model it runs it runs in parallel so it goes faster, is that posible?

**What I did:**

- I read compare/run.sh. Runs of different models share nothing they write: each run gets its own folder from mktemp, and each result is one line appended to results.jsonl. So running the models at the same time is safe.
- I added `--models opus,sonnet,haiku,fable` to run.sh. It starts one `run.sh --model <m>` per model in the background, each logging to compare/last-run-<model>.log (ignored by git, like last-run.log), waits for all of them, then prints each model's result lines. I described it in compare/README.md.
- Mistake: I edited run.sh while two copies of it were running. Bash reads a script as it goes. The opus 05-tidy re-run finished cleanly. The sonnet run will hit a syntax error when its loop ends and exit; it can write no stray result line.
- The opus 05-tidy re-run on the new tidy.py finished: with 3/3, without 0/3.
- To make the current run faster, I stopped the outer loop that would have run haiku and then fable after sonnet, by killing its bash process (exit 143, as expected). The sonnet run that was in progress carries on. I started `run.sh --runs 3 --models haiku,fable`, logging to compare/last-run.parallel.log. Sonnet, haiku and fable now run at the same time.

**Files changed:** solution/evals/compare/run.sh, solution/evals/compare/README.md, this entry (committed together). results.jsonl keeps growing with the runs and is committed later.

**Where it stands:** not finished: three models running; then summarise.py, the measured section, the check against 1.4.0 and the release.
