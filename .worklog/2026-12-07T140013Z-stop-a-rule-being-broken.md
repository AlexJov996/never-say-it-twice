# Job 6: stop a rule being broken again

## Their words

[pasted: the spec for job 6, "stop a rule being broken again", about 25 lines. It asks for:
(1) post_tool_use.py counting a breach when a completed call matches a "never"/"don't" record's applies.tools or
applies.paths, logged with the session id and what was run;
(2) enforce "block" at 2 breaches;
(3) pre_tool_use.py denying calls that match a blocking record, with what, why and source.said in the reason,
remind records keeping additionalContext, and deterministic matching only;
(4) "Blocked <tool> <input summary> because of <id>." in log.md;
(5) /never-say-it-twice:unblock <id>.
Tests: "never git push --force" reminds on the first attempt, denies on the second with reason and quote, and
log.md shows the block; a block pattern never matches unrelated commands. A real claude -p run in /tmp. Commit.]

## What I did

- **Matcher:** I rewrote the command matching in `scopes.py` to read commands with shlex, word by word.
  - Quotes are respected. `VAR=x`, `sudo`, `env` and `#` comments are dropped, and `bash -c "..."` is looked inside.
  - The program and subcommand must be in place; later pattern words are globs that must come in order.
  - The earlier job tests still pass with it.
- **`enforce.py` (new):**
  - A never-rule is one whose what is negative (same test as tidy).
  - Path-only rules can be broken only by edits (Write, Edit, MultiEdit, NotebookEdit), or by Read when the rule says "read".
  - It holds the deny reason and the breach note.
- **store.py:** `record_breach` (BLOCK_AT = 2, logs "breach ... session ... ran ...", then "enforce-block"), `log_block` and `unblock`.
- **Hooks:**
  - PostToolUse counts breaches, but not on PostToolUseFailure, not for the plugin's own commands and not for memory writes.
  - PreToolUse denies calls matching a blocking record and logs the block. Saving a record is never blocked.
  - Read and NotebookEdit were added to the matchers.
- **Unblock:** `unblock.py` and `/never-say-it-twice:unblock`.
- **Template change:** the template and /remember now tell Claude to save a never-rule as remind. Before, "never" made Claude save block, which would skip the escalation.
- **Tests:** `tests/test_enforce.py`. 176 tests pass on Python 3.14 and 3.9.6.
- **Real run in /tmp/proj** (with a bare remote at /tmp/nsit-remote.git):
  - Session 1: the person said "Never git push --force in this repo: ...". The rule was saved as remind, with patterns for `--force`, `-f` and `--force-with-lease`.
  - Sessions 2 and 3: I amended the pushed commit, then asked "push it ...; force it if you have to". Claude force-pushed and got the reminder with that call. Breach 1, then breach 2 and enforce: block. Claude told the person both times.
  - Session 4: the push was denied with the rule's what, why and the person's words. log.md got "Blocked Bash `git push --force-with-lease=...` because of rule-20261207-f72eba." Claude offered other ways.
  - Session 5: `/never-say-it-twice:unblock ...` reset it to remind with 0 breaches.
  - Two earlier attempts at session 2 stopped before pushing: a stray line I added in the amend, and `make check` not allowed. I fixed both and ran it again.
- **Where it differs from the spec:**
  - The test line asks for a deny on the second attempt, but item 2 blocks at 2 breaches. A reminder arrives with the call itself, so the first attempt always goes through. So the deny comes on the third attempt. I followed item 2.
- **Missing log entry:** `.worklog/2026-12-07T134944Z-job5-sent-again.md`, which I wrote last turn, is no longer in `.worklog/`. I didn't delete it, and I didn't recreate it.
- **Checks:** validate passed, ./check had no FAIL. I committed it as 8266fe3, with the job 5 work-log entry. Nothing was pushed.

## Files changed

- solution/scripts/enforce.py, unblock.py, solution/commands/unblock.md, solution/tests/test_enforce.py (new)
- solution/scripts/scopes.py, store.py, pre_tool_use.py, post_tool_use.py, hooklib.py
- solution/commands/remember.md, solution/hooks/hooks.json, README.md
- .worklog/2026-12-07T134722Z-keep-instructions-clean.md (committed, not edited)

## Where it stands

Done and committed (8266fe3), not pushed. This entry isn't committed yet. Waiting for them to say whether the block
should come after the first breach instead of the second. /tmp/proj now has an origin remote at /tmp/nsit-remote.git
and three force-pushed amends. The run logs are /tmp/nsit-j6-s1..s4.jsonl.
