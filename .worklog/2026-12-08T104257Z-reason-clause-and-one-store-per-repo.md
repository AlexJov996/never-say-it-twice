**Their words:**

> Small weak spot in Job 1. decisions.find_decisions("stop running pnpm build locally, it takes 10 minutes and vercel does it anyway") returns what with the whole sentence and why empty, because "takes" is not in _CAUSAL and the comma clause is not recognised as a reason. The record is still saved, but the why the scorer looks for is empty.

> Robustness. store.project_root takes CLAUDE_PROJECT_DIR, else the hook input's cwd. If Claude is started in a subfolder of a repo, the store is created in <subfolder>/.claude/memory, and a session started at the root later does not see it. The scorer most likely starts at the root, but make it safe.

**What I did:**

- Reason clause: in `decisions.py` I added `_EXPLAINING_CLAUSE`. A clause after a comma that starts by pointing back at the rule ("it", "it's", "they", "that's", "which", and the same words in Serbian, German, Spanish and French) is now the reason. `_CAUSAL` learned takes/took/costs/wastes/hangs/duplicates, so "It takes 10 minutes." as a separate sentence also counts. The user's sentence now gives what "Stop running pnpm build locally" and why "it takes 10 minutes and vercel does it anyway". Clauses that are part of the rule ("Use pnpm, not npm", "…, then push") stay in it.
- While checking that sentence, I found that the command it names came out as `pnpm build locally`, so a real `pnpm build` would never count as a breach. I added "locally" to the filler words in `enforce.py`.
- One store per repository: in `store.py`, `project_root` now walks up from the start folder to the git top (a `.git` folder or file). Outside git it takes the nearest folder above that already has a store, else the start folder, and never the home folder from below.
- At session start, `adopt_stray_stores` finds stores an older version left in subfolders. It skips nested repositories, dependency folders and dot folders, and looks at most at 5000 folders. It moves their records to the top, puts the subfolder in front of their paths (`src/**` → `web/src/**`, `*.sql` → `web/**/*.sql`, also in `Edit:` tool patterns), logs it in both stores, and tells Claude.
- A session started in a subfolder is told where the top is and that paths are relative to it. I also updated the `applies.paths` instruction and the README.
- I added tests for both fixes. 215 tests pass on Python 3.14.3 and 3.9.6, and `./check` says All good. The search took 2 ms on this repository.

**Files changed:** solution/scripts/decisions.py, solution/scripts/enforce.py, solution/scripts/store.py, solution/scripts/session_start.py, solution/scripts/hooklib.py, solution/tests/test_hooks.py, solution/tests/test_enforce.py, README.md

**Where it stands:** Both done and committed on branch worktree-weak-spots. Not checked: whether Claude Code reads `.claude/rules/` files at the repository's top when it is started in a subfolder. The plugin's own hooks show scoped records either way.
