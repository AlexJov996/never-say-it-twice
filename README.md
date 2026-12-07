# never-say-it-twice

A Claude Code plugin that gives Claude a project memory. It keeps what was agreed and why, notices when a rule
stops applying, brings each rule back only where it belongs, learns from what went wrong, keeps `CLAUDE.md` short,
and blocks an action when a written rule keeps getting broken.

> Work in progress: the plugin skeleton is in place and the features are being built.
> The challenge brief this answers is in [docs/challenge-brief.md](docs/challenge-brief.md).

## Install

```
/plugin marketplace add AlexJov996/never-say-it-twice
/plugin install never-say-it-twice@never-say-it-twice
```

Or try it from a clone, on another project: `./try-plugin ~/some-project`.

## What it writes where

Nothing yet. This section will list every file the plugin writes, and when.

## Network calls

None.

## Layout

```
solution/.claude-plugin/plugin.json   manifest
solution/hooks/hooks.json             hook config: SessionStart, UserPromptSubmit, PreToolUse, PostToolUse, Stop
solution/scripts/                     hook scripts (bash or Python 3.9+ standard library, hook JSON on stdin)
solution/commands/, solution/skills/  slash commands and skills
solution/tests/run_tests.sh           unit tests (python3 -m unittest discover)
```
