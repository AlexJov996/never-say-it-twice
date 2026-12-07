# Memory store and secret scrubber

## Their words

Design the memory store. It lives inside the project the plugin is used on (not in the plugin), at
.claude/memory/ with:
- index.md: one line per active record: id, kind, scope in a few words, one-line summary.
- records/<id>.md: one file per record.
- log.md: append-only history: when a record was added, retired, superseded, blocked something, with the id.

A record is a markdown file with a YAML frontmatter block holding exactly these fields:
id, kind (decision | rule | fact | failure | preference), what, why,
source.who (person | claude | tool-output; never a name or email), source.when (ISO UTC timestamp),
source.session (the session id from the hook input), source.said (the exact words, scrubbed of secrets),
applies.paths (list of globs; empty = everywhere), applies.tasks (list of words matched against the prompt),
applies.tools (list of patterns like "Bash:git push --force*" or "Edit"),
until (a condition in plain text that code can check, or "never"),
status (active | retired | superseded | stale), superseded_by (id or empty), breaches (number),
enforce (remind | block).

Write a Python module solution/scripts/store.py with functions to: create the store if missing, load all
records, write a record, update a field, append to the log, rebuild index.md from the active records, and
find an active record with the same subject (normalised path, command or topic words) so we can supersede
instead of duplicating.

Write a module solution/scripts/scrub.py with one function scrub(text) that removes secrets before anything is
written anywhere: the patterns from the ./check script (sk- keys, ghp_/gho_/github_pat_ tokens, npm_ tokens,
AKIA keys, xox Slack tokens, PRIVATE KEY blocks, user:password@ URLs, Bearer tokens) plus any KEY=, TOKEN=,
SECRET=, PASSWORD=, API_KEY= value pairs and any line that looks like it came from a .env file. Replace the
value with [removed]. Every write in store.py must go through scrub().

Write unit tests for both modules, including a test that plants each kind of secret in a record and asserts
none of it reaches disk. Run the tests. Commit.

## What I did

- I wrote solution/scripts/scrub.py. It covers the ./check patterns, plus Stripe, Google, GitLab and JWT tokens, `Authorization:` headers, `--password=` flags, secret-named `KEY=`/`key: value` pairs, `.env` lines, and `export NAME=value` anywhere in a line.
- I wrote solution/scripts/store.py with ensure_store, load_records, write_record, update_field, append_log, rebuild_index and find_same_subject. I also added add_record (it supersedes a record about the same subject), retire, and a file lock for parallel hooks.
- Records are YAML frontmatter with JSON-quoted strings, and store.py has its own small reader, so no PyYAML is needed. Only two functions write to disk (_write_text, _append_text), and both call scrub(). Each field is also scrubbed before rendering.
- I wrote tests: test_scrub.py, test_store.py, and secrets.py, which builds the fake secrets from pieces so that ./check doesn't flag the repo.
- Fixes the tests and checks led to:
  - URL credentials now drop the user too, because ./check flags `user:[removed]@`.
  - log notes are scrubbed before they are joined onto one line, which had let `.env` lines leak into log.md.
  - I fixed fake secrets that weren't really in their text, and added a guard test for that.
  - I reworded a comment and a sample that ./check flagged.
  - Same-subject matching was too eager on command prefixes, so I tightened it.
- With scrub() turned off inside store.py, both no-secret tests fail; with it on, they pass. All 35 tests pass on Python 3.14 and on the system Python 3.9.6. ./check shows no FAIL.
- I added the store layout and the no-secrets guarantee to README.md.
- I committed it as 37bfcea, together with the previous work-log entry. Nothing was pushed.

## Files changed

- solution/scripts/scrub.py (new)
- solution/scripts/store.py (new)
- solution/tests/secrets.py (new)
- solution/tests/test_scrub.py (new)
- solution/tests/test_store.py (new)
- README.md
- .worklog/2026-12-07T123212Z-commit-and-push.md (committed, not edited)

## Where it stands

Done and committed locally (37bfcea). It is not pushed: they didn't ask for a push this time. This entry is not committed yet. Nothing calls the store yet: the hooks come next.
