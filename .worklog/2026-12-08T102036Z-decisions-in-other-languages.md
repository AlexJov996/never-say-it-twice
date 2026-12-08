**Their words:**

> Weak spot in Job 1. The person may write in Serbian (or German, Spanish, French). decisions.find_decisions in scripts/decisions.py has English shapes only, so the Stop-hook safety net saves nothing for "Od sada fajlove u wiki/families ne menjamo rukom, samo kroz admin panel, jer admin čuva svaku liniju bajt za bajt." The UserPromptSubmit instruction in scripts/prompt_submit.py does not say that a decision in another language is still a decision, so Claude may skip it as well.

**What I did:**

- I read `decisions.py`, `prompt_submit.py`, `capture.py`, `stop.py` and the decision tests. Besides the English-only shapes, I found three more English-only spots on the same path: the sentence splitter only started a new sentence before an ASCII capital, the "remember" trigger words were English only, and the Stop hook's duplicate check (`stop._norm`, `store.topic_words`) dropped every non-ASCII letter.
- I wrote failing tests first:
  - a table of decisions in Serbian (Latin, Cyrillic, without diacritics), German, Spanish and French with the expected kind, what and why, including their exact sentence;
  - sentences in those languages that must not count as decisions;
  - splitting sentences that start with Č, Ш or ¿;
  - the Stop hook saving the Serbian sentence;
  - a fully Cyrillic decision Claude already saved not being saved twice;
  - the prompt instruction saying "in any language".
- I added the shapes to `decisions.py`: from now on, always/never, we decided, let's use, X not Y, preferences, reason words, "I don't know"-style sentences, lead-ins. Words that are also English ("car", "da", "pues") count as reason words only after a comma. `what` and `why` stay in the language the person wrote.
- My first Cyrillic duplicate test passed for the wrong reason: only the Latin "CI" was left after normalising. I changed it to all-Cyrillic, saw it fail, then made `stop._norm` and `store.topic_words` keep letters of any script.
- I checked ordinary English prompts for false positives. "Nothing is verboten here" was taken as a rule, so I now require "ist verboten" / "est interdit", and added it to the tests.
- I added the remember words in those languages to `capture.py`, a sentence to the UserPromptSubmit instruction (a decision in any language is a decision; keep said as written; what and why in their language), and a line to the README.
- All 194 tests pass on Python 3.14.3 and 3.9.6, and `./check` says "All good". I did not run the live evals.

**Files changed:** solution/scripts/decisions.py, solution/scripts/capture.py, solution/scripts/prompt_submit.py, solution/scripts/stop.py, solution/scripts/store.py, solution/tests/test_hooks.py, README.md

**Where it stands:** Done, committed on branch `worktree-weak-spots` and pushed. Not merged into main. Still English-only, and not changed here: `tidy.polarity` (which decides whether a rule is a "never" rule for breach counting and contradictions), the `until` conditions, and the pairing of alternatives in `store.py`, so a never-rule in Serbian is saved but not yet enforced.
