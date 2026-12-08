**Their words:**

yes, count each act once

**What I did:**

- I added two tests to CorrectionTest in test_hooks.py.
  - First test: a prompt, then `npm install` counted by PostToolUse (breach 1), then "you used npm again, I told you we use pnpm". The breaches must stay at 1, and the output must say "already counted". This one failed before the fix (2 != 1).
  - Second test, a guard against skipping too much: a breach from another session, and one from an earlier turn of this session, don't stop the correction from counting. It passed before and after.
- prompt_submit.py: each prompt now saves the size of log.md at that moment in .claude/memory/.prompts/<session>. When a correction fits a rule, the hook checks log.md after the previous prompt's offset for a "breach <id>: session <this session> ran …" line, meaning a tool call was counted. If one is there, nothing more is counted, and Claude is told the call was already counted (breach N of 2). I used the log offset, not a time, so prompts and breaches in the same second can't be mixed up. Corrections in a row with no call between still each count, as before.
- store.py: .prompts/ is added to the store's .gitignore. README: I added the exception to the correction sentence.
- run_tests.sh: 249 tests OK on Python 3.13 and 3.9.6. ./check: All good. Committed as 24ad03c.

**Files changed:**

- solution/scripts/prompt_submit.py
- solution/scripts/store.py
- solution/tests/test_hooks.py
- README.md

**Where it stands:**

Done and committed.
