# Secret safety nets and scenario evals

## Their words

[pasted: "Two safety nets before polish." about 20 lines, in two parts.
1. Secrets: an end-to-end claude -p test in /tmp where the person gives an API key "sk-ant-abc123…", a command
prints "TOKEN=ghp_xxxxxxxx…" and .env holds a database password. It greps .claude/memory, .claude/rules,
CLAUDE.md and the plugin's files for each value. pre_tool_use.py must deny a Read of .env*, *.pem, credentials*
or .netrc on the plugin's capture path. scrub() must drop any line with "=" and a value longer than 16 mixed
letters and digits.
2. Scenario evals: solution/evals/ with one folder per job (01-remember … 06-block). Each folder holds a
fixture, session1.txt, session2.txt and check.sh. run.sh uses the exact try-plugin flags and appends to
runs.jsonl. README.md shows "N/6 passed".
"Run everything. Fix every failure. Commit."]

## What I did

- **scrub():**
  - Drops a line holding "=" and a value of 17 or more mixed letters and digits. In a record field, the field name stays.
  - Removes the project's .env secret values (secret names, or random-looking values) wherever they appear. Every store write uses that.
  - Two older scrub tests expected the context around a TOKEN= line to stay. I changed them, because the new rule drops the whole line.
- **The capture path:**
  - I took it to mean a turn whose prompt asks for something to be remembered.
  - New capture.py: UserPromptSubmit marks the session, Stop clears the mark.
  - While the mark is set, PreToolUse denies Reads of .env*, *.pem, credentials* and .netrc.
  - Added unit tests for all of this.
- **e2e_secrets.sh** (solution/tests/): the key and token are random on each run.
  - The first run "failed" because my own evals README quoted the password. I reworded it and took the value out of the code comments.
  - Second run: everything passed, with 3 records saved and none of the values anywhere.
- **Evals:** I wrote six scenarios plus run.sh and lib.sh. 5/6 passed on the first run.
  - 04 failed: in a fresh, untrusted folder, Claude Code ignores the fixture's settings.json allow list, so `make test` never ran.
  - I checked that trust doesn't carry over to subfolders of a trusted folder. That briefly created ~/.cache/nsit-evals/trustcheck, which I removed.
  - I rewrote 04 around `git log main` on a repo whose branch is trunk. It passed: the plugin learned "use trunk", and session 2 had no failing command.
  - The secrets test had the same approval problem with `make deploy`, so it now uses `cat deploy.log`.
  - 06 replays two breaches through the PostToolUse hook between sessions. The README says so.
- **Checks:**
  - 179 unit tests pass on Python 3.14 and 3.9.
  - validate passed, ./check had no FAIL.
  - Committed as 421ae69, including last turn's work-log entry. Not pushed.

## Files changed

- solution/scripts/scrub.py, store.py, pre_tool_use.py, prompt_submit.py, stop.py, capture.py (new)
- solution/tests/test_scrub.py, solution/tests/e2e_secrets.sh (new)
- solution/evals/ (new: run.sh, lib.sh, README.md, runs.jsonl, 01-remember … 06-block)
- README.md
- .worklog/2026-12-07T140013Z-stop-a-rule-being-broken.md (committed, not edited)

## Where it stands

Done and committed (421ae69), not pushed. This entry isn't committed yet.
