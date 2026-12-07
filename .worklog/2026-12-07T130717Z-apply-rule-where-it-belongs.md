# Job 3: apply a rule only where it belongs

## Their words

(they also ran /context, which isn't a message to me)

apply a rule only where it belongs. A scoped record must appear only in the folder, task or moment it
is meant for, and nowhere else.

1. PreToolUse hook (scripts/pre_tool_use.py) on Edit, Write, MultiEdit, Read and Bash: match the file path or
   command in the tool input against every active record's applies.paths (globs) and applies.tools
   (tool name plus pattern). For each match, return the record's what, why and source as additionalContext in
   hookSpecificOutput. Deliver each record at most once per session: keep a marker file per session id under
   .claude/memory/.delivered/ (git-ignored by a .gitignore the store writes).

2. UserPromptSubmit: extend prompt_submit.py so it also matches applies.tasks words against the prompt and
   adds matching records as context, once per session.

3. For records with applies.paths, also write a native scoped rule file the project loads by itself:
   .claude/rules/<id>.md with a frontmatter "paths:" list and the what and why in the body. Keep it in sync
   when the record changes status (retired or superseded records remove their rule file).

4. Nothing scoped ever goes into CLAUDE.md or into the SessionStart printout.

Unit tests: a record scoped to src/api/** fires for src/api/users.ts and stays quiet for src/ui/App.tsx; a
record with tools "Bash:psql*" fires for a psql command and not for ls. Then test for real with claude -p in the
/tmp project as before: record a rule for src/api/**, then ask Claude to edit a file in src/ui and a file in
src/api, and show me that the rule reached only the second. Commit.

## What I did

- I wrote scripts/scopes.py:
  - gitignore-style globs, plus tool patterns ("Bash:psql*" is also checked against each part of a chained command; "Edit:src/**");
  - task words (whole words, or word starts for longer words);
  - once-per-session delivery markers in .claude/memory/.delivered/<session>.
- pre_tool_use.py now adds scoped records as additionalContext on Edit/Write/MultiEdit/Read/Bash. It also reads paths out of Bash commands. prompt_submit.py adds task-matched records, and both deliver each record once per session.
- The store now writes .claude/memory/.gitignore and keeps .claude/rules/<id>.md in step on every index rebuild. It only ever touches files that carry its marker line. update_field now rebuilds the index too.
- SessionStart now shows only fully project-wide records, plus a count of scoped ones. Scoped records (paths, tasks or tools) aren't listed at all. On compact/clear it resets the session's delivered marker.
- The first real run exposed a bug: a record with paths dist/** and tools [Edit, Write] fired on an Edit in src/ui, because I had joined paths and tools with OR. I changed it so both must match when both are set, and added a test.
- Tests: tests/test_scopes.py (the src/api vs src/ui and psql vs ls cases, plus once-per-session, compaction, tasks, rule-file sync, leaving the person's own files alone, and no CLAUDE.md). The secret test now also walks .claude/rules/. 81 tests pass on Python 3.14 and on the system 3.9.6.
- The real run in the /tmp project:
  - /remember saved the src/api/** rule and its rule file was written;
  - an edit session (with --permission-mode acceptEdits so the edits could happen in -p) showed the rule's context attached only to the Read of src/api/users.ts, and nothing on the src/ui Read or Edit;
  - Claude mentioned the zod rule in its answer.
- ./check shows no FAIL. I committed it as 3e8233c, together with the previous work-log entry. Nothing was pushed.

## Files changed

- solution/scripts/scopes.py (new), pre_tool_use.py, prompt_submit.py, session_start.py, hooklib.py, store.py
- solution/hooks/hooks.json (PreToolUse matcher now includes Read)
- solution/tests/test_scopes.py (new), test_hooks.py, test_store.py
- README.md
- .worklog/2026-12-07T125727Z-remember-what-was-agreed.md (committed, not edited)

## Where it stands

Done and committed locally (3e8233c), not pushed. This entry is not committed yet. The /tmp project and the run logs /tmp/nsit-run3.jsonl and /tmp/nsit-run4.jsonl are still there.
