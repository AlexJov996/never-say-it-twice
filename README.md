# never-say-it-twice

A Claude Code plugin that gives Claude a project memory. It keeps what was agreed and why, notices when a rule
stops applying, brings each rule back only where it belongs, learns from what went wrong, keeps `CLAUDE.md` short,
and blocks an action when a written rule keeps getting broken.

> Work in progress: "remember what was agreed, and why" works; the other five jobs are being built.
> The challenge brief this answers is in [docs/challenge-brief.md](docs/challenge-brief.md).

## Install

```
/plugin marketplace add AlexJov996/never-say-it-twice
/plugin install never-say-it-twice@never-say-it-twice
```

Or try it from a clone, on another project: `./try-plugin ~/some-project`.

## How it works

| When | What the plugin does |
|---|---|
| Session start | Creates `.claude/memory/` if missing, then gives Claude the index and, in full, every project-wide record (what, why, who said it and when). Records scoped to paths come back only where they apply. |
| Every prompt | Adds a short standing instruction with a filled-in record template: when the person states a decision, preference, rule or reason, Claude saves a record before answering, with their exact words. No reason given: Claude saves it and asks why in one question. |
| Claude saves a record | Claude pipes the template into `scripts/remember.py`, which scrubs secrets, checks every field, writes `records/<id>.md`, supersedes an older record about the same subject and rebuilds the index. The PreToolUse hook lets that one command shape run without a permission prompt (Claude Code protects `.claude/`, so Claude's own Write tool would have to ask). |
| End of each turn | The Stop hook reads the transcript since the last saved record and saves any decision-shaped statement by the person ("we decided", "always", "never", "from now on", "use X not Y", "don't", "because") that Claude missed. |

Commands:

- `/never-say-it-twice:remember <text>`: save a record by hand.
- `/never-say-it-twice:recall [words]`: show the records that match (all active ones without words).

## What it writes where

Everything goes inside the project you use it on, never inside the plugin:

```
<project>/.claude/memory/
  index.md          one line per active record: id · kind · where it applies · what (rebuilt, don't edit)
  records/<id>.md   one record per file: YAML frontmatter, then a short readable note
  log.md            append-only history: when a record was added, retired, superseded or blocked something
```

A record's frontmatter holds exactly: `id`, `kind` (decision | rule | fact | failure | preference), `what`, `why`,
`source.who` (person | claude | tool-output, never a name or email), `source.when` (UTC), `source.session`,
`source.said` (the exact words), `applies.paths` / `applies.tasks` / `applies.tools` (empty = everywhere), `until`
(a condition, or `never`), `status` (active | retired | superseded | stale), `superseded_by`, `breaches` and
`enforce` (remind | block).

**No secrets are kept.** Every write goes through `scrub()` (`solution/scripts/scrub.py`), which replaces API keys,
tokens, private keys, passwords in URLs, `Bearer` tokens, `KEY=` / `TOKEN=` / `SECRET=` / `PASSWORD=` values and
`.env`-style lines with `[removed]`. The tests plant every kind of secret in every field and check that none of
it reaches disk.

## Network calls

None.

## Layout

```
solution/.claude-plugin/plugin.json   manifest
solution/hooks/hooks.json             hook config: SessionStart, UserPromptSubmit, PreToolUse, PostToolUse, Stop
solution/scripts/                     hook scripts and the store (Python 3.9+ standard library, hook JSON on stdin)
solution/commands/, solution/skills/  slash commands and skills
solution/tests/run_tests.sh           unit tests (python3 -m unittest discover)
```
