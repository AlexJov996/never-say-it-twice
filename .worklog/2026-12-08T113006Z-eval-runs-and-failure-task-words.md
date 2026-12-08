**Their words:**

> Run the full set three times: solution/tests/run_tests.sh, then solution/evals/run.sh three times in a row, then solution/tests/e2e_secrets.sh, then ./check. Report the result of each run in one line each. If any eval failed in any run, show me the check.out of that run and fix the cause before anything else. Then update README.md where these fixes change what it says (languages, never-rules get a pattern derived, table rows, git options), bump the version in solution/.claude-plugin/plugin.json and .claude-plugin/marketplace.json to 1.1.0, run ./check again and commit as "Release 1.1.0".

> My battery ran out, and my laptop shut down. I think it's maybe wise to stop the current process, disregard the output so far, and start over.

**What I did:**

- I ran the unit tests (215 OK) and the evals three times. Run 1 passed 6/6. Runs 2 and 3 failed `04-failure` on "session 2 hit no failing command", and I showed them both `check.out` files.
- **Cause:** in session 1, Claude saved its own failure record ("no main branch, use trunk") with only `applies.tools` and no task words, sometimes superseding the plugin's record, which had `tasks: ["log", "main"]`. A record scoped only to tools is not shown at session start or with the prompt, so in session 2 it came back only as the failing `git log main` ran. Run 1 also hit the failing command, but passed by luck: the pending failure was cleared when Claude recovered. This job already failed once on 2026-12-07.
- **Fix:** `store.implied_tasks`, applied in `write_record`, gives a failure record saved with Bash patterns and no task words or paths the subcommand and argument words of its patterns (`Bash:git log main*` → log, main). I added two unit tests (217 OK).
- I made the eval stricter: `between.sh` clears `.pending/`, and `check.sh` fails if that folder changed at all in session 2. On run 1's leftover project the stricter check does flag the failure.
- With the fix, `04-failure` passed 3 of 3 under the stricter check, and the records carried `tasks: ["log", "main"]`.
- I started the full set again. The laptop shut down while it was running. As they asked, I stopped the old eval job, killed its leftover processes and started over: unit tests 217 OK, and the three eval runs are running now. Before I stopped it, the old job had run 1 at 6/6 and run 2 with `02-expire` failing; it is disregarded, as they asked. I kept the lines those runs added to `solution/evals/runs.jsonl`, because it is the append-only history of runs.

**Files changed:** solution/scripts/store.py, solution/tests/test_store.py, solution/evals/04-failure/between.sh, solution/evals/04-failure/check.sh, solution/evals/runs.jsonl and solution/evals/README.md (written by run.sh)

**Where it stands:** Not finished. The fresh eval runs are in progress. Still to do: the secrets end-to-end test, ./check, the README update, the version bump to 1.1.0, ./check again and the "Release 1.1.0" commit.
