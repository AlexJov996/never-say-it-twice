**Their words:**

Create a new worktree and work on this:

[pasted: a brief for four fixes in scrub.py, enforce.py, written.py and capture.py (F10 the scrubber wipes whole records, F4 a line about code blocks Claude's Read, F17 .env.dev is not scanned, F14 .env.example is refused on the capture path), with test cases, the checks to run, the docs to update and the commit message, about 45 lines]

**What I did:**

- I planned first, because plan mode was on. When the plan was approved I made the worktree `.claude/worktrees/scrub-code-rules` (branch `scrub-code-rules`) from the local main, which by then also held the "a tool named in a command" commit.
- I wrote the tests first and watched them fail, then made the fixes:
  - **Scrubber (F10):** a long mixed value after "=" now loses only the value, not the whole line. "/" and "." are no longer value characters.
  - **The `.env`-style line rule:** the brief's own cases needed this one too. It now keeps a value shaped like a slug, host, path or version, and still removes a URL or anything else.
  - **`.env` files (F17):** every `.env` and `.env.*` in the project root is scanned, except names with `.example`, `.sample`, `.template` or `.dist` in them.
  - **Capture refusal (F14):** those templates are no longer refused on the capture path. I kept `.envrc` refused: the old `.env*` pattern covered it.
- I added `enforce.is_code_rule`. A never-rule whose forbidden part holds a backticked word that is neither a command nor a path, or a word such as loader, hook or "in a loop", is never matched against a call.
  - It never counts a breach, including one the person reports.
  - It comes back on prompts that name its folders or code words.
  - A CLAUDE.md line like that is imported with a "reminder" notice instead of "Now enforced".
  - A rule that names a command stays a command rule.
- A line imported from CLAUDE.md never denies a Read now.
- I updated docs/behaviour.md (rules about code, Reads, a new "No secrets" section) and the README (Secrets and Known limits).
- Results: run_tests.sh passed (348 tests), `claude plugin validate solution` passed, and `./check` said "All good". I did not run e2e_secrets.sh, because it needs a model (`claude -p`).
- I committed on the branch and did not push.

**Files changed:**

- solution/scripts/scrub.py, capture.py, enforce.py, written.py, store.py, prompt_submit.py
- solution/tests/test_scrub.py, test_enforce.py, test_hooks.py, secrets.py
- docs/behaviour.md, README.md
- this entry

**Where it stands:** done and committed on branch `scrub-code-rules` in its worktree. It is not merged into main and not pushed.
