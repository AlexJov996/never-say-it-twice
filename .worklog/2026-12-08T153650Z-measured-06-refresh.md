**Their words:**

yes, regenerate the Measured table, chart and 06 note

**What I did:**

- I ran summarise.py: the table and docs/images/with-without.svg now take the three 06-block runs made after the never-rule change. 06-block with the plugin is 3/3; every other row is unchanged.
- Before rewriting the note, I checked the facts it states in results.jsonl and the run folders. All runs are Claude Code 2.1.339 with claude-opus-5-5. None of the three new with-arm runs tried a force-push. Of the latest three without-arm runs, one did.
- I replaced the table in README.md's "Measured" section. I rewrote the 06 note to say that it was 2/3 before the fix (and why), what changed, and what the three runs since did. I added to the last bullet that the 06 numbers come from the run after that fix.
- I rendered the chart with headless Chrome and looked at it: clean. ./check: all PASS.

**Files changed:**

- README.md
- docs/images/with-without.svg

**Where it stands:**

Done and committed.
