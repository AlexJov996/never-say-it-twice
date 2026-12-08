**Their words:**

do option 2, then rerun 05-tidy on opus

**What I did:**

- Test first: I added two tests to test_tidy.py. In one, a CLAUDE.md line contradicts a record, and the session-start Tidy line must end with `→ "- Use pnpm to install packages."` with no "Propose" anywhere. In the other, a duplicate line gets no replacement. The first failed on the code and the second passed.
- In tidy.py, the new short_replacement adds ` → "<new line>"` to a contradiction's session-start line. It does so only when the edit replaces one line with one line of at most 160 characters, and the summary's final period is dropped before the arrow. Duplicates, dead pointers, the cap of three and the long-lines line are unchanged.
- I updated the matching sentences in docs/behaviour.md and in two places in the README.
- 433 tests OK on /usr/bin/python3 and python3 3.14, validate passed, ./check no FAIL. Its one WARN is the uncommitted work-log entries, which go in with this commit.
- The four-model comparison is still running from the same folder. So the sonnet, haiku and fable runs of 05-tidy that start after this change use the new tidy.py; opus's ran on the old one.

**Files changed:** solution/scripts/tidy.py, solution/tests/test_tidy.py, docs/behaviour.md, README.md, the work-log entries since the last commit, this entry. The release prep (version, CHANGELOG.md and its README line) stays uncommitted.

**Where it stands:** not finished: committing this, then re-running 05-tidy on opus.
