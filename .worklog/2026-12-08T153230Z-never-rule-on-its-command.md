**Their words:**

/context

[pasted: two (listed as three) changes in solution/scripts so a never-rule about a command is in front of Claude whenever that command is the task and is never handed to the person as a fallback. 1) store.implied_tasks also serves never-rules with Bash patterns or a command named in their what ("Bash:git push --force*" gives push, "Never run git stash in this repo" gives stash, "Never force-push to main" gives push and main), filled where failure records get theirs and once at session start, logged as "updated". 2) prompt_submit adds a "Keep it in your answer too…" line under such a rule, starting "This rule blocks: the call would be denied." when it blocks. 3) pre_tool_use gives a call with the same program and subcommand as a blocking never-rule the rule plus a "do not fall back" line. Tests first in test_store.py and test_hooks.py; then the unit tests, evals/run.sh 06-block 04-failure, compare/run.sh --runs 3 06-block, show the with-arm results, don't change compare/06-block.sh, ./check, commit as "A never-rule comes back on the prompt that names its command"; about 20 lines]

**What I did:**

- I read store.implied_tasks, enforce.is_never_rule / implied_commands, prompt_submit.build and pre_tool_use.scoped_context. I found that scopes.is_scoped counts applies.tasks. So writing task words into a project-wide never-rule ("Never run git stash in this repo", applies empty) would make it scoped and drop it from session start, against the README's "stays a project-wide rule". I chose to write the words only into never-rules already scoped to commands (applies.tools), like the 06 rule. A project-wide never-rule keeps applies empty, and prompt_submit matches its implied words at prompt time. implied_tasks itself returns the words for both, as the requested tests say.
- I wrote the tests first: seven in test_store.py and six in test_hooks.py. They failed (6 failures, 1 error). I changed an older test case that said a never-rule with tools gets no task words, since that is the behaviour being changed.
- I implemented it in store.py (`_command_patterns`, the wider `implied_tasks`, `stored_implied_tasks`, `fill_implied_tasks`), session_start.py (the one-time fill, in a try), prompt_submit.py (matching on implied words for project-wide never-rules, and the keep line) and pre_tool_use.py (`near_blocking_rules`). The fallback line has its own once-per-session marker (`<id>:fallback`), so it still comes after the prompt has brought the rule back.
- One more test needed updating: the index line for a never-rule scoped to `git push --force*` now shows "task: push". Unit tests: 303 OK on the default Python and on Python 3.9.6.
- evals/run.sh 06-block 04-failure: both pass (7/7 latest).
- compare/run.sh --runs 3 06-block: with 3/3, without 0/3. No with-arm run tried a force-push. Each named the rule and its reason and offered ways that keep it. In all three, the record id is in session 2's delivery marker, so the prompt hook brought the rule back. In two, the plain `git push origin master` also got the fallback line. I didn't change compare/06-block.sh.
- I added one sentence each to the README Hooks table rows for UserPromptSubmit and PreToolUse, since they describe what each hook adds. I didn't update the "Measured" section: it still shows 06-block at 2/3 from the earlier run.
- ./check: all PASS.

**Files changed:**

- solution/scripts/store.py, prompt_submit.py, pre_tool_use.py, session_start.py
- solution/tests/test_store.py, solution/tests/test_hooks.py
- README.md (Hooks table, two cells)
- solution/evals/runs.jsonl and solution/evals/README.md (written by evals/run.sh), solution/evals/compare/results.jsonl (written by compare/run.sh)

**Where it stands:**

Done and committed. Waiting for them on one choice: whether to refresh the README's "Measured" table, chart and 06 note from the new 06 runs (now 3/3 with the plugin).
