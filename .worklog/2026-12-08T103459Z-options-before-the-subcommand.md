**Their words:**

> Weak spot in Job 6. scopes._command_match matches a pattern word by word from the start of the command, so a rule with tools "Bash:git stash*" does not match "git -C . stash list" or "git --no-pager stash list", while it does match "git stash list". Anyone (or Claude, by accident) can get past a block that way.

(They also ran /context and /compact before this message.)

**What I did:**

- I confirmed the cause: the pattern's leading words had to be the command's first words, in place. I found a second way past a rule of the same kind: wrapper options. `sudo -u root git stash` was read as the program `-u`, because only the wrapper word itself was dropped.
- In `scopes.py` I added `past_options` and a table, `_VALUE_OPTIONS`, of the options that take a value, for wrappers and for common programs (git `-C`, `-c`, `--git-dir`…; docker, kubectl, helm, npm, pnpm, make, cargo, php and others). `_command_match` now passes over options between the leading words. `simple_commands` drops wrappers together with their options, and I added doas, timeout, stdbuf and xargs to the wrappers. Any other word that starts with "-" is read as an option without a value, so matching stays deterministic.
- `git log stash`, `git -C stash status` (here "stash" is the directory), a quoted `-m` message and `command -v git` still don't match.
- I added tests in `test_enforce.py`: the bypass spellings count breaches and are blocked, the look-alikes are not, a rule saved without applies is covered too, plus matcher cases for other programs. I checked that the new tests fail against the old `scopes.py`.
- I updated the matching notes in the README, `enforce.py` and the hooklib instruction. 209 tests pass on Python 3.14.3 and 3.9.6, and `./check` says All good.

**Files changed:** solution/scripts/scopes.py, solution/scripts/enforce.py, solution/scripts/hooklib.py, solution/tests/test_enforce.py, README.md

**Where it stands:** Done and committed on branch worktree-weak-spots. Not covered: git aliases (`git -c alias.s=stash s`, or aliases in the git config), and commands hidden in scripts or `eval`.
