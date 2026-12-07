# Job 5: keep the instructions clean

## Their words

[pasted: the spec for job 5, "keep the instructions clean", about 25 lines. It asks for:
(1) store.py supersedes an active record on the same subject when a record is written, sets superseded_by, logs
both and prints one line saying what replaced what, so there are never two active records on one subject;
(2) solution/scripts/tidy.py and /never-say-it-twice:tidy reporting duplicate records, contradictions, CLAUDE.md
lines that duplicate a record or each other, lines over 200 characters, dead pointers and CLAUDE.md over 150 lines,
with CLAUDE.md proposals as the exact old line and new line (or "remove"), never applied by itself;
(3) a proposed CLAUDE.md line replaces the line it contradicts, quoting it, instead of being appended;
(4) tidy at SessionStart when the store changed, findings only, at most ten lines.
Tests: two records on one subject leave one active; a CLAUDE.md "use yarn" line plus a new decision "use pnpm"
gives a proposal that replaces the yarn line. Commit.]

## What I did

- **store.py:**
  - A new record now supersedes every active record on its subject, not just the closest one.
  - It treats a different pick among alternatives (yarn/pnpm/npm, jest/vitest, tabs/spaces, and a few more) as the same subject, even with no word in common.
  - It logs both sides ("added X ... (replaces Y)", "superseded Y: by X: ...").
  - `replaced_line()` gives the one line, which remember.py, the Stop hook and the PostToolUse hook print. store.py returns the line instead of printing it, because printing inside the store would break the hooks' JSON output.
  - A failure record about a command no longer replaces a decision that has no command.
- **tidy.py and `/never-say-it-twice:tidy`:**
  - It reports duplicate and contradicting records; CLAUDE.md lines that contradict a record, repeat a scoped one, or repeat or contradict each other; long lines; files over 150 lines; and dead pointers.
  - A contradiction between alternatives is fixed by swapping one word ("- Use yarn to install dependencies." becomes "- Use pnpm to install dependencies.").
  - Dead pointers use git to find renames: `make test` becomes `make check`, `scripts/` becomes `bin/`.
  - Of two contradicting CLAUDE.md lines, the older one (by git blame) is proposed for removal.
  - `--propose` gives the line a new rule should replace.
- **Item 3:**
  - When the prompt mentions CLAUDE.md or making something permanent, Claude is told to run `tidy.py --propose`. That command runs without a permission prompt.
  - PreToolUse refuses a CLAUDE.md edit that adds a line contradicting or repeating a line that stays, and quotes that line.
- **SessionStart:**
  - It runs tidy when a record or CLAUDE.md changed (`.claude/memory/.tidy`, git-ignored), at most ten lines.
  - The job-2 stale notice for a CLAUDE.md line now names the exact replacement.
  - A project-wide record that CLAUDE.md already states isn't printed twice. I made that change after a live run showed tidy proposing to remove the CLAUDE.md line the person had just asked for.
- **Tests:**
  - I added `tests/test_tidy.py`, including both tests you asked for, and fixed false positives found on a sample CLAUDE.md ("Use yarn to install" read as a script called "to"; snapshot rules for components vs API payloads).
  - 165 tests pass on Python 3.14 and 3.9.6.
- **Real runs in /tmp/proj** (CLAUDE.md line 5 "- Use yarn to install dependencies."):
  - "We're switching to pnpm ... Make that a permanent rule in CLAUDE.md." Claude saved the decision, ran `tidy.py --propose` and got "replace line 5". Its in-place Edit was refused only because `-p` doesn't grant write permission.
  - Continued with "Yes, go ahead": line 5 was replaced in place.
  - Asked to append "- Install dependencies with yarn.": the hook refused it and quoted line 5, and Claude asked the person what to do.
  - `/never-say-it-twice:tidy` on a messy sample reported 4 findings with old/new lines and changed nothing.
- Validate passed. ./check has no FAIL. I committed it as 1aae6de, with the previous work-log entry. Nothing was pushed.

## Files changed

- solution/scripts/tidy.py, solution/commands/tidy.md, solution/tests/test_tidy.py (new)
- solution/scripts/store.py, stale.py, session_start.py, pre_tool_use.py, prompt_submit.py, remember.py, stop.py, post_tool_use.py
- solution/tests/test_stale.py
- README.md
- .worklog/2026-12-07T133414Z-know-when-a-rule-stops.md (committed, not edited)

## Where it stands

Done and committed (1aae6de), not pushed. This entry isn't committed yet. /tmp/proj has new commits and records
from the runs. /tmp/nsit-tidy is a throwaway copy of the sample. The run logs are /tmp/nsit-j5-s1..s3.jsonl.
