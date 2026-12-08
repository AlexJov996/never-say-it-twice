**Their words:**

[pasted: the task brief "Job 6 gap": import hand-written "never" lines from CLAUDE.md and .claude/rules/*.md as rule records at session start, keyed by a hash of the line, retired when the line changes, not imported when a record already says it, not printed twice, deny message quoting the line and its number; failing tests first in solution/tests/test_hooks.py, then run_tests.sh, ./check, a README paragraph under "Stops a rule being broken again", and a commit "Never-lines written by hand in CLAUDE.md are enforced too". About 15 lines]

**What I did:**

- I wrote WrittenNeverRulesTest in test_hooks.py, 8 tests. They cover: two never-lines in CLAUDE.md become two active rule records with the right implied command and path; a committed line takes its time from git blame; two `npm install` breaches turn the rule into a block, and the third call is denied naming CLAUDE.md line 3 and quoting the line; an Edit of src/generated/a.ts is a breach and src/main.ts is not; a second session start changes nothing; removing or changing a line retires its record; a record that already says it means nothing is imported; a .claude/rules file is imported, but not one scoped to paths. Seven failed before the fix. The eighth passed with nothing imported, so I made it check that two records exist first.
- I added solution/scripts/written.py. It reads CLAUDE.md, .claude/CLAUDE.md and the person's own .claude/rules/*.md files. It skips files the plugin wrote and files with a `paths:` frontmatter. It imports each negative rule line that names a command (enforce.implied_commands), or a path in the project after an edit verb (enforce.implied_paths). So "Never commit .env" is left alone. The record id is "rule-md-" plus a hash of the line. why is "written in CLAUDE.md line N" and is kept up to date when the line moves. said is the line as written, and when comes from git blame, or now if the line isn't committed. Records whose line is gone are retired with "<file> line N was changed or removed".
- store.py got WRITTEN_PREFIX and import_record, which writes and logs a record without superseding anything. session_start.py runs the import, adds a notice saying which lines are now enforced, checks rules files too when leaving out records CLAUDE.md already states, and skips imported records in the stale check. enforce.deny_reason quotes the imported line: 'The person wrote it in CLAUDE.md line 3: "- Never run `npm install`"'.
- I ran the hooks by hand on a scratch project to read the session-start notice and the deny text. I added the README paragraph.
- run_tests.sh: 242 tests OK on Python 3.13 and on /usr/bin/python3 3.9.6. ./check: All good. Committed as a7f1e0a with the message asked for.

**Files changed:**

- solution/scripts/written.py (new)
- solution/scripts/store.py
- solution/scripts/session_start.py
- solution/scripts/enforce.py
- solution/tests/test_hooks.py
- README.md

**Where it stands:**

Done and committed. Choices I made that they may want to review: a line is imported only once, so a record they retired or unblocked by hand stays that way while the line remains. Path lines need an edit verb. Rules files scoped to `paths:` are not imported.
