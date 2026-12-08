**Their words:**

(no new message from the person; the comparison runs finished)

**What I did:**

- All runs finished: opus (with 05-tidy re-run on the new tidy.py), sonnet, haiku and fable. I ran summarise.py with its charts written to a scratch folder, so the repo's charts are unchanged.
- Against 1.4.0's "with" counts, one job fell: 04-failure on haiku, 1/3 now against 3/3. Every other "with" count is the same, opus 05-tidy included (3/3 after the re-run). As the plan says, I stopped and did not release.
- I read both failing haiku runs. Each saved a failure record in session 1 ("Use `git log … trunk`, not `git log main …`", on Bash:git log main*, tasks log and main). In session 2, haiku still put `git log … main` in its first command, then used trunk, and showed the right three commits. The check fails on the `git log main`.
- I replayed the hooks on a copy of the first failing run's project with the current code and with the 1.4.0 code (from git archive of the 1.4.0 commit). Session start was the same. The prompt brought the same failure record back in both. The only difference was the saving template's notes. So in session 2 haiku saw what 1.4.0 would have shown it.
- In results.jsonl, haiku's 1.4.0 runs of this job also failed while a record was shown (the 16:03 run, before the chain fix). The README's 3/3 came from three runs after that fix.
- I committed results.jsonl with this entry. The release prep (version 1.5.0, CHANGELOG.md, its README line) stays uncommitted, and the README's measured section is not updated.

**Files changed:** solution/evals/compare/results.jsonl, this entry.

**Where it stands:** blocked: waiting for the person to decide about haiku 04-failure before the release.
