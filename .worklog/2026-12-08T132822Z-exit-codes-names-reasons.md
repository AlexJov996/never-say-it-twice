**Their words:**

/context

[pasted: the task brief "Three small borrowings": (1) in failures.py, a command whose output ends with its own non-zero exit code ("EXIT: 1", "exit code: 127", "BUILD EXIT=2", "status 1", a printed PIPESTATUS) is a failure, except the plugin's own remember/tidy commands and a printed 0; (2) a new source.by field with the names a decision is attributed to ("Priya decided", "Sara and I agreed", "per Mira", "according to the build lead Mira", also in Serbian, German, Spanish, French), else the project's git user.name, shown as "person (Mira)" in the record, the index and at session start, filled by the Stop hook and pre-filled in the prompt template; (3) remember.py prints one line when the why is weak (empty, a habit word only, repeats the what, or only says how the rule came up). Failing tests first, run_tests.sh, ./check, README field list, and a commit "Printed exit codes, who by name, and a reason check". About 20 lines]

**What I did:**

- /context was a built-in command that showed context usage. I did nothing for it.
- Tests first. In test_hooks.py I added PrintedExitCodeTest (10 output cases, the plugin's own commands, and a hook run that keeps "./build.sh" pending) and WhoByNameTest (names in all five languages; the Stop hook saving the name; the git name fallback, and empty without one; record, index and session-start rendering; the template; scrubbing). In test_store.py I added WeakReasonTest. All failed before the fix except the plugin-commands guard. The name tests turn off the global git config, because `git config user.name` falls back to it.
- failures.py: printed_exit_code reads the last non-empty stdout line. A labelled code (EXIT/exit code/status/rc) always counts. A bare number, or several, counts only when the command asked for $? or PIPESTATUS. Zero is not a failure, and the plugin's remember.py and tidy.py commands are skipped. failed_in_output uses it.
- decisions.py: attributed_names, with name patterns for the five languages. A name is a capitalised word with a lower-case letter after its first, and not a pronoun or other common capitalised word. "Priya decided ..." and "Sara and I agreed ..." are now decisions too; before, only "we decided" was. Their lead-ins are stripped from what ("per Mira" too). find_decisions returns "by".
- store.py: the new field source.by (scrubbed like every field) and source_label "person (Mira)". It is used in the record's new "Source:" line, as a new last column of index.md, and in the rules files. hooklib.py: git_user_name, the template's by pre-filled, and describe using the label. stop.py fills by from the names, or the git name. prompt_submit.py pre-fills the template. remember.py fills the git name for a person's record with no by, and prints reason_note.
- remember.py reason_note covers decisions, rules and preferences, not failures or facts. It flags an empty why, habit-only words, a why whose topic words (compared by stem) are three or more of the what's and nothing else, and how-it-came-up phrases. It prints one line asking what goes wrong without the rule.
- Problems I fixed along the way:
  - "Wir haben uns ... entschieden" was read as a name pattern, which broke an existing test. Not-name words are now kept out of the name pattern itself.
  - I updated three existing tests for the intended changes: the index line, the frontmatter field list, and a stale test that asserted no "note" at all, which the new no-why note now prints.
- README: I updated the field list, the index line, the why sentence and the failure paragraph. I also added .prompts/ to the per-session files; I had missed it in the earlier change.
- run_tests.sh: 275 tests OK on Python 3.13 and 3.9.6. ./check: All good. Committed as 1381180.

**Files changed:**

- solution/scripts/failures.py
- solution/scripts/decisions.py
- solution/scripts/store.py
- solution/scripts/hooklib.py
- solution/scripts/stop.py
- solution/scripts/prompt_submit.py
- solution/scripts/remember.py
- solution/tests/test_hooks.py
- solution/tests/test_store.py
- solution/tests/test_stale.py
- README.md

**Where it stands:**

Done and committed. Choices I told them about: "empty" is one of the weak cases, so the line prints for a missing why too; imported CLAUDE.md lines don't get a by name; German nouns after "laut" can be taken for names.
