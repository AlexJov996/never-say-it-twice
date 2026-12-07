# Job 2: know when a rule stops applying

## Their words

[pasted: the spec for job 2, "know when a rule stops applying", about 30 lines. It asks for:
(1) solution/scripts/conditions.py, which evaluates a record's "until": after <date>, branch <name> merged (git
branch --merged on the default branch), tag <name> exists, file <path> exists / gone, <file> contains / lacks
<text>, never; unknown text is unknown, never met;
(2) at SessionStart, retiring records whose until is met: status retired, .claude/rules file removed, logged, one
line "Retired <id>: <what>, because <condition> is now true."; never deleting the record file;
(3) stale detection at SessionStart for records and CLAUDE.md lines that name a path, a package.json/Makefile
script or a command, with the "Possibly stale: ... Confirm or retire with /never-say-it-twice:retire <id>."
notice, and no change to CLAUDE.md without the person's OK;
(4) the /never-say-it-twice:retire <id> [reason] command.
Then unit tests for every condition form and the stale checker, a real test in /tmp (until "file src/legacy
exists", folder deleted, next session shows it retired; a CLAUDE.md "run make test" line with the target renamed
shows the stale notice), and a commit.]

## What I did

- I wrote `conditions.py`.
  - It handles every requested form, with some looser wording, and also "the redesign branch is merged".
  - Text it can't read is unknown. So is "gone" without the word "file" and with no / or . in the name: otherwise "until the migration is gone" would retire a record at once.
  - A branch with no commits of its own doesn't count as merged. A deleted branch counts by its merge commit.
- I wrote `stale.py`, which finds paths, package.json scripts, make targets and commands in a record or a CLAUDE.md line, and checks them.
  - In prose, "make"/"npm" count only after a verb like "run". "make sure" and "npm is slow" are English, not commands.
  - A missing path counts only if it existed once (in git history, or seen by an earlier check in `.claude/memory/.seen`). The first unit test run showed why: a record for `src/api/**` in a new project was being marked stale.
  - Git-ignored paths, programs on PATH, and words found in the project count as there.
- SessionStart now:
  - retires records whose `until` is met (record kept, rule file removed, logged);
  - marks stale records and lists stale CLAUDE.md lines with the edit to propose;
  - makes a stale record active again when what it points at comes back;
  - tells Claude to pass these on in its first reply. Its timeout went from 10s to 20s.
- I added `retire.py` and `/never-say-it-twice:retire <id> [reason]`. `<id> keep` keeps a stale record, and no arguments lists the stale ones.
- If `remember.py` gets `until: file X exists` while X exists, it saves `file X gone` and says so. The Stop hook now takes a checkable "until ..." out of what the person said. The template notes list the forms.
- Tests: `tests/test_conditions.py` and `tests/test_stale.py`. 139 tests pass on Python 3.14 and 3.9.6.
- Real test in /tmp/proj. I added src/legacy, a Makefile with `test`, and CLAUDE.md "Before pushing, run make test.", and committed them.
  - Session 1: `/never-say-it-twice:remember ... until file src/legacy exists`. Claude saved it with until "file src/legacy gone" and told the person why, since the folder exists.
  - I added a "Run `make test` before every push" record through remember.py, deleted src/legacy, renamed the target to `check`, and committed.
  - Session 2: the SessionStart output had "Retired rule-20261207-d529fa: ..., because file src/legacy gone is now true." and "Possibly stale" lines for the record and for CLAUDE.md line 5. Claude's first reply passed all three on and offered the CLAUDE.md edit. CLAUDE.md was unchanged.
  - Session 3: `/never-say-it-twice:retire rule-20261207-67f634 we run make check now` retired it.
- Validate passed. ./check has no FAIL. I committed it as 4a277b0, with the previous work-log entry. Nothing was pushed.

## Files changed

- solution/scripts/conditions.py, stale.py, retire.py (new)
- solution/scripts/session_start.py, remember.py, decisions.py, stop.py, hooklib.py, store.py
- solution/scripts/failures.py, scopes.py, scrub.py (made executable only)
- solution/commands/retire.md (new)
- solution/hooks/hooks.json (SessionStart timeout)
- solution/tests/test_conditions.py, test_stale.py (new)
- README.md
- .worklog/2026-12-07T131512Z-learn-from-failures.md (committed, not edited)

## Where it stands

Done and committed (4a277b0), not pushed. This entry isn't committed yet. The /tmp/proj test project now has a
Makefile, a CLAUDE.md and two more commits. The run logs are /tmp/nsit-j2-s1.jsonl to s3.jsonl.
