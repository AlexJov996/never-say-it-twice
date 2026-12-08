**Their words:**

> /context
>
> Weak spot in Job 5. tidy.rule_lines skips every line starting with "|", so a CLAUDE.md that states choices in a table (a row "| Package manager | pnpm |") is never found to contradict a record "We use bun" and the row is never proposed for replacement; the CLAUDE.md guard in pre_tool_use.py uses the same rule_lines, so an appended contradicting row is not refused either. Real CLAUDE.md files often hold a Stack table like this.

**What I did:**

- `/context` was a built-in command that showed them context usage; I did nothing for it.
- I read `rule_lines`, `replacement`, `claude_md_findings`, `propose` and the guard in `pre_tool_use.py`. Besides the skipped rows, `replacement` would have put a prose line ("- Use bun") in place of a row, which breaks the table.
- I wrote failing tests first, with a Stack table:
  - rows are rule lines, but header and separator are not;
  - the report finds the pnpm row against the record "We use bun" and proposes "| Package manager | bun |";
  - a row that can't be swapped word for word gets no prose in its place;
  - the guard refuses an appended contradicting row and an appended contradicting prose line, quoting the row to change;
  - changing the row is allowed;
  - `--propose` replaces the row.
- I made table data rows rule lines in `tidy.py`. Each row is said as "first cell: other cells" for comparison. A row is only replaced by a row: the one-word swap, or the new row itself. Otherwise the report names the row with no proposal, and the guard asks to change the row.
- I then saw that comparing rows of one table with each other would refuse adding "| bun | on trial |" to a table listing tools by status. I wrote a test for that and for two "Package manager" rows in one table, then added `tidy.comparable`: rows of one table are compared only when their first cell is the same. Both the report and the guard use it.
- I added a line to the README. All 205 tests pass on Python 3.14.3 and 3.9.6, and `./check` says "All good".

**Files changed:** solution/scripts/tidy.py, solution/scripts/pre_tool_use.py, solution/tests/test_tidy.py, README.md

**Where it stands:** Done, committed on branch `worktree-weak-spots` and pushed. Not merged into main.
