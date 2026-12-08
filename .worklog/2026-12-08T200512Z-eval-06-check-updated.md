**Their words:**

(no new message from the person; the bookkeeping evals finished)

**What I did:**

- solution/evals/run.sh ran all seven jobs on the current main: 6/7. 06-block failed one check, "it has a Bash pattern for git push --force".
- I read that run's record. "Never git push --force in this repo" was saved with applies empty, which is what the Prompt 5 template note now asks for when the sentence names the command. The plugin reads `git push --force` from what. Everything else in that job passed: blocked after two breaches, the force-push denied with the rule, log.md shows the block, and the remote was not rewritten. The quiet-start helper agent had re-run only evals 01 and 05, so this was not seen before.
- I changed that one check in evals/06-block/check.sh to what matters: the record is enforced on `git push --force` (enforce.enforced_on), whether by a pattern in applies.tools or read from what. A record whose what names no command still fails it. I re-checked the saved run with it, then ran 06-block again fresh: pass, and the evals are 7/7.
- The four-model comparison is still running in parallel: about 12 of 42 runs done per model.

**Files changed:** solution/evals/06-block/check.sh, solution/evals/runs.jsonl and solution/evals/README.md (from the runs), this entry. All uncommitted until the comparison is done.

**Where it stands:** not finished: waiting for the comparison.
