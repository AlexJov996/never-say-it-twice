**Their words:**

In solution/scripts/scopes.py, a glob "dir/**" does not match the folder "dir" itself, so "rm -rf src/generated" breaks no rule about src/generated/**. Tests first in solution/tests/test_scopes.py and test_enforce.py: glob_match("src/generated/**", "src/generated") is True, glob_match("src/**", "src") is True, glob_match("src/generated/**", "src/generated-old") is False; a record with applies.paths ["src/generated/**"] matches Bash "rm -rf src/generated", "mv src/generated src/old" and "rm -r ./src/generated/", and not "ls src/generated". Fix glob_match: a pattern ending in "/**" also matches the path equal to the part before it. Run the tests, ./check, commit as "Deleting or moving a protected folder whole counts".

**What I did:**

- I added the three glob cases to GlobTest in test_scopes.py. In test_enforce.py I added test_deleting_or_moving_the_folder_whole_is_a_breach to ShellWriteTest; it runs each command through the PostToolUse hook against a rule with paths ["src/generated/**"].
- The tests failed on the folder itself (2 glob cases, 3 commands). "src/generated-old" and "ls src/generated" already gave the right answer.
- In scopes.glob_match, a pattern ending in "/**" now also matches the path that equals the part before it. The match is anchored, so "src/generated-old" still doesn't match.
- Results: 284 tests OK, ./check "All good". I committed 701f5d1 "Deleting or moving a protected folder whole counts". This work-log entry is not committed.

**Files changed:** solution/scripts/scopes.py, solution/tests/test_scopes.py, solution/tests/test_enforce.py, .worklog/2026-12-08T141108Z-folder-glob-matches-folder.md

**Where it stands:** done. This entry is waiting to be committed.
