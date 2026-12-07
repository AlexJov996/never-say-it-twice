# Plugin skeleton

## Their words

Read README.md, CLAUDE.md, check and try-plugin in this repo before doing anything. They are the spec and the
scoring. Then tell me in ten lines how the plugin will be scored and what that means for how we build it. Do not
write code yet.

Then set up the plugin skeleton in solution/:
- .claude-plugin/plugin.json with name "never-say-it-twice", version 0.1.0, a one-line description, and the
  hooks, commands and skills fields pointing at the folders below.
- hooks/hooks.json (empty hook lists for now, one entry per event we will use: SessionStart, UserPromptSubmit,
  PreToolUse, PostToolUse, Stop).
- scripts/ for the hook scripts. All scripts are bash or Python 3 using only the standard library, and must run
  on Python 3.9, because macOS ships 3.9. No pip, no npm, no jq. Every script takes the hook JSON on stdin and
  reads the plugin root from the CLAUDE_PLUGIN_ROOT environment variable.
- commands/ and skills/ folders, empty for now.
- tests/ with a run_tests.sh that runs python3 -m unittest discover.
Update .claude-plugin/marketplace.json at the top of the repo with owner name "<your name>".
Run `claude plugin validate solution` and `./check` and fix anything they complain about. Commit with a short
message. Never squash, rebase or force-push in this repo.

## What I did

- I read README.md, CLAUDE.md, check, try-plugin, the two manifests and .claude/settings.json, then gave a ten-line summary of how the plugin is scored and what that means for how we build it.
- I wrote solution/.claude-plugin/plugin.json (name, version 0.1.0, one-line description, author, plus hooks, commands and skills paths) and solution/hooks/hooks.json with empty lists for the five events.
- I added scripts/README.md with the script rules (bash or Python 3.9 stdlib, JSON on stdin, CLAUDE_PLUGIN_ROOT), plus .gitkeep files in commands/ and skills/.
- I added tests/run_tests.sh, which runs `python3 -m unittest discover`, and a small test that checks the manifest and hooks.json. It passes on Python 3.14 and on the system Python 3.9.6.
- I set the marketplace owner to the git user name, AlexJov996, and reused the new description there.
- `claude plugin validate solution` passed. Its only warnings were about the plugin directory (no LICENSE, no icon), which don't affect ./check. I added the author field to fix the author warning, and confirmed that the plugin loads with 5 hook events counted once.
- ./check failed because README.md was still the challenge brief. I moved the brief to docs/challenge-brief.md with git mv and wrote a short README of our own (install, what it writes, network calls, layout). I also added a .gitignore for .idea/, .DS_Store and __pycache__/.
- I committed it as c795847 on main. There was no squash, rebase or force-push.

## Files changed

- .claude-plugin/marketplace.json
- .gitignore
- README.md
- docs/challenge-brief.md (moved from README.md)
- solution/.claude-plugin/plugin.json
- solution/hooks/hooks.json
- solution/scripts/README.md
- solution/commands/.gitkeep
- solution/skills/.gitkeep
- solution/tests/__init__.py
- solution/tests/run_tests.sh
- solution/tests/test_skeleton.py

## Where it stands

Done. ./check shows no FAIL. Its one WARN was about the empty work log, which this entry fixes. This entry is written after the commit, so it is not committed yet: it goes in with the next commit.
