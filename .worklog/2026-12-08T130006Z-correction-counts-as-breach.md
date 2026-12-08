**Their words:**

[pasted: the task brief "Job 6 gap": when the person says a rule was broken ("you did it again", "I told you never to run npm", "how many times do I have to say"), count a breach on the one never-rule the prompt fits, in prompt_submit.py, with correction cues in English, Serbian, German, Spanish and French, at least two shared topic words with exactly one never-rule or one when only one matches, logged with the session and the scrubbed first 120 characters, noted through enforce.breach_note; failing tests first in solution/tests/test_hooks.py, then run_tests.sh, ./check, one README sentence, and a commit "A correction from the person counts as a breach". About 10 lines]

**What I did:**

- I wrote CorrectionTest in test_hooks.py, 5 tests:
  - "you used npm again, I told you we use pnpm" adds one breach and names the rule;
  - a second correction makes the rule block;
  - corrections in Serbian, German, Spanish and French count;
  - "please run the tests again" and a prompt with no cue count nothing;
  - a prompt that fits two never-rules equally counts nothing.
  The positive tests failed before the fix. My first negative assertion was wrong: the standing instruction already prints "breaches" from the record template. I changed it to look for the note's own words.
- prompt_submit.py: I added CORRECTION_CUE, corrected_rule and counted_correction.
  - A prompt with a cue is compared with each active never-rule by store.topic_words. Cue words and words for actions ("told", "run", "edit"…) are taken out first, so "please run the tests again" can't fit "Never run …".
  - It picks the single best rule when that rule shares two words or more, or one word when no other rule shares any. A tie counts nothing.
  - The breach goes through store.record_breach. The note for Claude comes first in the hook context.
- store.record_breach got ran=False, so the log reads 'session X: said by the person "…"' instead of "ran". enforce.breach_note got said_by_person=True, with its own wording.
- My first tie test used two docker rules. Adding the second one superseded the first as the same subject, so the test was wrong. I swapped them for two staging rules that stay active side by side, checked that both are active, and checked by hand that either rule alone does count.
- I added one README sentence. run_tests.sh: 247 tests OK on Python 3.13 and 3.9.6. ./check: All good. Committed as ad74f68.

**Files changed:**

- solution/scripts/prompt_submit.py
- solution/scripts/enforce.py
- solution/scripts/store.py
- solution/tests/test_hooks.py
- README.md

**Where it stands:**

Done and committed. Open point I told them about: if Claude ran npm and PostToolUse already counted that, the person saying "you used npm again" counts a second breach for the same act, so the rule blocks right away.
