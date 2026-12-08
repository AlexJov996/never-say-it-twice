**Their words:**

[pasted: a brief to restyle README.md with the three committed drawings (img tags with given alt texts, nothing else), in a fixed order of eleven sections. Six short job paragraphs with everything cut moved unchanged to docs/behaviour.md, a placeholder for the comparison, Install / Commands / What it writes / Hooks as now, Network calls plus a short Secrets paragraph, a new Known limits list, and Tests and evals and Layout with docs/images/ and docs/behaviour.md added. Plain voice, no "twice" alone as a name, check every link, run ./check, commit as "README: drawings, two-session story, known limits"; about 25 lines]

**What I did:**

- I wrote `docs/behaviour.md` with a script that copies the old "What it does" paragraphs out of README.md byte for byte, under the six job headings. Then I checked that every non-empty line of the old section is in it unchanged.
- I rewrote README.md in the order asked. Banner and bold line, then "In two sessions" with its drawing and paragraph. Then "The six jobs" with its drawing and six paragraphs of 4 to 5 lines each, the multilingual paragraph unchanged, and the link to docs/behaviour.md. Then the placeholder line under "Measured". Install, Commands, What it writes, Hooks, Network calls, and Tests and evals are copied from the old README. Layout got two new lines for docs/images/ and docs/behaviour.md.
- I moved the secrets part out of "What it writes, and where" into the new Secrets paragraph, so it isn't said twice. The rest of that section is unchanged.
- Before writing Known limits I read the code. The exit-code regex in failures.py reads EXIT, exit code, exit status, rc, return code, and a bare number when the command asked for `$?`. Shell writes are found by scopes.written_paths_in_command, which resolves paths against the hook's working directory.
- I checked that every link and image path in README.md and docs/behaviour.md resolves, that there are three images and no external links, and that "twice" is never used outside the name. ./check: all PASS.
- The with/without run from earlier finished in the background while I worked. I didn't touch its results here.

**Files changed:**

- README.md
- docs/behaviour.md (new)

**Where it stands:**

Done and committed. The "Measured" section still holds the placeholder, waiting for the comparison results.
