# Job 4: learn from what went wrong

## Their words

learn from what went wrong, so the next session does not fail the same way.

1. PostToolUse hook (scripts/post_tool_use.py) on Bash: look at tool_response; if the command exited non-zero
   or the output has an error pattern, save a pending failure (command, first two lines of the error, scrubbed,
   timestamp) to .claude/memory/.pending/. When a later Bash command on the same subject (same program or
   script name, different form) succeeds, write a record: kind "failure", what "use <working command>, not
   <failing command>", why "<the error>", source.who "tool-output", applies.tools the failing command pattern.
   Clear the pending entry.

2. Extend the standing instruction in prompt_submit.py: when something failed and Claude found out how the
   project really works (a different command, a config it needed, a step that must come first), record it as a
   failure record with the reason.

3. Because the record's applies.tools is the failing pattern, the PreToolUse hook from Job 3 will show it right
   before the same mistake next time. Make sure that path works.

Test with claude -p in the /tmp project: give it a package.json where "npm test" fails with a message saying to
use pnpm, and "pnpm test" works. Session 1: ask it to run the tests. Session 2: ask it to run the tests again
and show me that it got the record before running and went straight to pnpm. Commit.

## What I did

- With a throwaway probe plugin in /tmp (since deleted), I found that a non-zero Bash exit fires PostToolUseFailure, whose input has "error": "Exit code N\n<output>". It does not fire PostToolUse, which has no exit code. So I registered post_tool_use.py for both events.
- I wrote scripts/failures.py:
  - the main command of a chain, its pattern and its subject words; a shared script/subcommand word, in a different command, counts as the same subject;
  - query tools like grep and ls are ignored;
  - error lines are picked past npm's banner;
  - pending failures go in .claude/memory/.pending/, scrubbed, 6h expiry, at most 20;
  - a failure record is written with who tool-output, tools "Bash:<pattern>*" and the script word as a task.
- The store's .gitignore now includes .pending/, and existing .gitignore files get missing lines added. The standing instruction now asks Claude to save what it learns from a failure as kind failure.
- Real runs found two problems, both fixed:
  - My first test project gave the answer away (file and commit message), so Claude never ran npm test. I rebuilt it to look ordinary.
  - Claude ran `npm test 2>&1 | tail -40`, which Claude Code reports as success, so the hook missed the failure. Pipes into output filters are now judged by error lines in the output. The plugin also skips learning when a record already covers the failing command.
- Tests: tests/test_failures.py, plus the skeleton test now checks every hook script exists. 94 tests pass on Python 3.14 and 3.9.6.
- Real runs in the /tmp project (memory cleared first):
  - session 1 ran npm test (failed), then pnpm test, and the hook saved fail-20261207-38726a;
  - session 2's transcript shows the record delivered with the prompt (task word "test") before its only tool call, `pnpm test`;
  - the PreToolUse path for "npm test" is covered by a unit test that runs the real hook script; in the real session 2 Claude never ran npm test, so that path wasn't exercised live.
- ./check shows no FAIL. I committed it as cbf31ec, together with the previous work-log entry. Nothing was pushed.

## Files changed

- solution/scripts/failures.py (new), post_tool_use.py, prompt_submit.py, store.py
- solution/hooks/hooks.json (PostToolUse on Bash; new PostToolUseFailure)
- solution/tests/test_failures.py (new), test_skeleton.py
- README.md
- .worklog/2026-12-07T130717Z-apply-rule-where-it-belongs.md (committed, not edited)

## Where it stands

Done and committed locally (cbf31ec), not pushed. This entry is not committed yet. /tmp/proj was rebuilt for this test (its old memory and git history were replaced). The run logs /tmp/nsit-run5.jsonl and /tmp/nsit-run6.jsonl are still there.
