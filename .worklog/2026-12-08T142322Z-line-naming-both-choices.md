**Their words:**

In solution/scripts/tidy.py, relation("Don't use npm, we use pnpm.", "We use pnpm now") and relation("Never use npm, use pnpm", "Use pnpm, not npm") return "contradiction", so tidy proposes replacing a CLAUDE.md line that agrees with the record. Tests first in solution/tests/test_tidy.py: those two pairs are "duplicate"; ("Don't use npm", "Use pnpm") stays None, ("Use yarn", "Use pnpm") stays "contradiction", ("Never use npm, use pnpm", "Use npm") is "contradiction", ("Don't use npm, we use pnpm", "Never use pnpm") is "contradiction". Fix in relation / choice_relation: when a statement names two members of one store.ALTERNATIVES group, the one it chooses is the member not under its negation (the member after "use"/"we use"/"always" or after the comma that follows the forbidden part, see enforce._forbidden_part); compare chosen members, not polarity. Then add a tidy test with CLAUDE.md "Don't use npm, we use pnpm." and an active record "We use pnpm now": findings(root, dead_pointers=False) holds no contradiction (a "duplicate" finding is fine). Run the tests, ./check, commit as "A line that names both choices agrees with the one it picks".

**What I did:**

- First I checked what each pair gives today. store.choices already read the chosen member right in every pair. The wrong answer came from relation: with the same choice on both sides, it fell back to comparing do / don't.
- I also found that "Don't use npm or yarn, use pnpm" counted yarn as chosen, since only words up to three after a negation were rejected. Once relation stops comparing do / don't, that line would agree with "Use yarn".
- Tests first in test_tidy.py: your six pairs, plus ("Don't use npm or yarn, use pnpm", "Use yarn") as a contradiction, each checked both ways round. I also added the findings test with that CLAUDE.md line and the record "We use pnpm now". 3 tests failed before the fix.
- Fix:
  - tidy.choices is store.choices plus one rule: every member in the forbidden part of a never-statement (enforce._forbidden_part, imported inside the function because enforce imports tidy) is rejected.
  - store.choice_relation takes an optional choices_of; tidy.relation and tidy.replacement pass tidy.choices.
  - When the choices are "same" and either statement names one member it chooses and one it rejects, relation returns "duplicate" instead of comparing do / don't.
- Not changed: store's own call to choice_relation, in its supersede check, still uses the plain store.choices.
- Results: 291 tests OK, ./check "All good". I committed the change and this entry together.

**Files changed:** solution/scripts/tidy.py, solution/scripts/store.py, solution/tests/test_tidy.py, .worklog/2026-12-08T142322Z-line-naming-both-choices.md

**Where it stands:** done.
