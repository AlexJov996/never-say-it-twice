# never-say-it-twice

A Claude Code plugin that gives Claude a project memory. It keeps what was agreed and why, notices when a rule
stops applying, brings each rule back only where it belongs, learns from what went wrong, keeps `CLAUDE.md` short,
and blocks an action when a written rule keeps getting broken.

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
| Session start, before that | Every active record's `until` is checked. When it is now true the record is retired (its file stays, its `.claude/rules` file goes, `log.md` says why) and Claude is told: "Retired `<id>`: `<what>`, because `<condition>` is now true." Then every active record and every line of the project's `CLAUDE.md` is checked for what it points at: paths, `package.json` scripts (`npm run x`, `pnpm x`), make targets (`make test`) and commands. A record pointing at something gone is marked `stale`; a `CLAUDE.md` line is only listed, with the edit to propose: `CLAUDE.md` is never changed by the plugin. Claude passes these on in its first reply. |
| Every prompt | Adds a short standing instruction with a filled-in record template: when the person states a decision, preference, rule or reason, Claude saves a record before answering, with their exact words. No reason given: Claude saves it and asks why in one question. |
| Claude saves a record | Claude pipes the template into `scripts/remember.py`, which scrubs secrets, checks every field, writes `records/<id>.md`, supersedes every older active record about the same subject (same path, command or topic words, or a different pick among alternatives such as yarn / pnpm or jest / vitest), logs both sides, prints one line saying what replaced what, and rebuilds the index. There is never more than one active record per subject. The PreToolUse hook lets that one command shape run without a permission prompt (Claude Code protects `.claude/`, so Claude's own Write tool would have to ask). |
| Session start, when the store or `CLAUDE.md` changed | `tidy.py` runs and its findings (at most ten lines) are passed on: duplicate or contradicting records, `CLAUDE.md` lines that contradict a record or repeat each other, lines over 200 characters, `CLAUDE.md` over 150 lines. Each `CLAUDE.md` finding comes with the exact old line and the exact new line (or "remove"); nothing is applied until the person accepts. A project-wide record that `CLAUDE.md` already states is not printed a second time. |
| The person asks to make a rule permanent in `CLAUDE.md` | Claude is told to run `tidy.py --propose` with the new line first. It finds the line the new one contradicts and proposes replacing it, quoting it exactly ("- Use yarn to install dependencies." → "- Use pnpm to install dependencies."), instead of adding a second line. If Claude still tries to add a line to `CLAUDE.md` that contradicts or repeats one that stays, the PreToolUse hook refuses the edit and quotes the line to replace. |
| A tool touches a file or runs a command | A record scoped with `applies.paths` (globs like `src/api/**`) or `applies.tools` (like `Bash:psql*`) is added as context for that tool call, once per session. With both set, both must match. Nothing scoped is shown at session start or written to `CLAUDE.md`. |
| A prompt names a task | A record whose `applies.tasks` words appear in the prompt comes with it, once per session. |
| A call went through that a "never" / "don't" rule forbids | PostToolUse matches the finished call against every active record with `applies.tools` or `applies.paths` whose `what` forbids something ("Never …", "Don't …", "… is forbidden"). A match is a breach: `breaches` goes up by one, `log.md` gets the session id and what was run, and Claude is told to say so. At two breaches the record's `enforce` becomes `block`. A failed call (`PostToolUseFailure`) is not a breach. |
| A call would break a blocking rule | PreToolUse denies it (`permissionDecision: deny`). The reason quotes the rule's what, why and the person's own words, says how often it was broken, and names `/never-say-it-twice:unblock <id>`. `log.md` gets "Blocked Bash \`git push -f origin main\` because of rule-…". A rule with `enforce: remind` keeps adding its reminder instead. |
| A Bash command fails | Kept as a pending failure in `.claude/memory/.pending/` (command and the first error lines, scrubbed). Claude Code reports a non-zero exit as `PostToolUseFailure`; for `cmd 2>&1 \| tail` it reports success, so there the output is read for error lines. |
| A different form of it works | Same script or subcommand word, different command (`npm test` failed, `pnpm test` worked): a `failure` record "Use `pnpm test`, not `npm test`", why = the error, `source.who: tool-output`, scoped to the failing command (`Bash:npm test*`) and its script word as a task. It comes back with a prompt about that task, and right before the failing command. Claude is also told to save what it learns from a failure itself. |
| End of each turn | The Stop hook reads the transcript since the last saved record and saves any decision-shaped statement by the person ("we decided", "always", "never", "from now on", "use X not Y", "don't", "because") that Claude missed. |

Commands:

- `/never-say-it-twice:remember <text>`: save a record by hand.
- `/never-say-it-twice:recall [words]`: show the records that match (all active ones without words).
- `/never-say-it-twice:unblock <id> [reason]`: a blocking rule goes back to reminding and its breaches to 0 (the
  reason is logged), for when the person decides the block is wrong. No arguments lists the blocking rules.
- `/never-say-it-twice:tidy`: the full tidy report, with every proposed `CLAUDE.md` edit as old line / new line.
- `/never-say-it-twice:retire <id> [reason]`: retire a record that no longer holds; `<id> keep` keeps one flagged
  as possibly stale (and stops flagging it for what was missing); no arguments lists the stale ones.

Matching a command to a rule is code, never a judgment call. A pattern like `Bash:git push --force*` is read word
by word, the way the shell reads the command (quotes respected; `VAR=x`, `sudo`, `env` dropped; `bash -c "…"` looked
inside; each `;`, `&&`, `|` part on its own). The program and subcommand (`git push`) must be the command's first
words, and every later word (`--force*`, a glob) must come after them in order. So `git push origin main --force`
and `cd repo && git push --force` match, and `git push origin main`, `git commit -m "… git push --force …"` and
`echo git push --force` never do. A rule scoped only to paths (`dist/**`, by glob) is about changing those files, so
only Write, Edit, MultiEdit and NotebookEdit can break it, or Read when the rule says "read".

`until` forms the plugin checks (anything else is "unknown", which never retires a record):

| Form | True when |
|---|---|
| `never` | never |
| `after 2027-01-31` | the day has passed (also `2027-01-31T09:00Z`, `31 January 2027`) |
| `branch redesign merged` | `git branch --merged <default branch>` lists it (a branch with no commits of its own doesn't count), or, once deleted, a merge commit for it is on the default branch |
| `tag v2.0 exists` | `git tag -l v2.0` finds it |
| `file src/legacy exists` / `file src/legacy gone` | the path (or glob) is there / is not |
| `package.json contains "vitest"` / `package.json lacks "jest"` | the file has the text / doesn't (unknown when the file is missing) |

A record saved with `until: file src/legacy exists` while `src/legacy` exists can only mean "while it exists", so
`remember.py` saves it as `file src/legacy gone` and says so. Other conditions that are already true get a warning.

Staleness is cautious. A missing path counts only if it was there once: in git's history, or seen at an earlier
session start (`.claude/memory/.seen`). So a rule for a folder that is still to be made is not stale. Paths git
ignores (`.env`, `dist/`), programs found on `PATH`, and command words found anywhere in the project count as
there. A record flagged stale becomes active again when what it points at comes back.

## What it writes where

Everything goes inside the project you use it on, never inside the plugin:

```
<project>/.claude/memory/
  index.md          one line per active record: id · kind · where it applies · what (rebuilt, don't edit)
  records/<id>.md   one record per file: YAML frontmatter, then a short readable note
  log.md            append-only history: when a record was added, retired, superseded or blocked something
<project>/.claude/rules/<id>.md   a native scoped rule for each active record with applies.paths
```

Also, for every active record scoped to paths, a native Claude Code rule, `.claude/rules/<id>.md`, with a
`paths:` frontmatter list: Claude Code loads it by itself when it works on a matching file. It is removed when the
record is retired or superseded. The plugin only touches rule files that carry its marker line. Per-session
delivery markers (`.claude/memory/.delivered/`), pending failures (`.claude/memory/.pending/`), the paths seen
present (`.claude/memory/.seen`) and tidy's last-run stamp (`.claude/memory/.tidy`) are kept out of git by the store's own `.gitignore`.

A record's frontmatter holds exactly: `id`, `kind` (decision | rule | fact | failure | preference), `what`, `why`,
`source.who` (person | claude | tool-output, never a name or email), `source.when` (UTC), `source.session`,
`source.said` (the exact words), `applies.paths` / `applies.tasks` / `applies.tools` (empty = everywhere), `until`
(a condition, or `never`), `status` (active | retired | superseded | stale), `superseded_by`, `breaches` and
`enforce` (remind | block).

**No secrets are kept.** Every write goes through `scrub()` (`solution/scripts/scrub.py`), which replaces API keys,
tokens, private keys, passwords in URLs, `Bearer` tokens, `KEY=` / `TOKEN=` / `SECRET=` / `PASSWORD=` values and
`.env`-style lines with `[removed]`. Two safety nets sit behind that:

- **Long values.** Any line with `=` followed by more than 16 characters of mixed letters and digits is dropped,
  whatever the name. In a record's field (`what: …`), the name stays and the rest of the line goes.
- **Values from `.env`.** Values in the project's `.env` files whose name says secret (`DB_PASSWORD`, `API_KEY`), or
  that look random, are removed wherever they show up, also in plain words ("the password is …").

While a turn is saving memory (the person asked for something to be remembered), PreToolUse refuses any Read of
`.env*`, `*.pem`, `credentials*` or `.netrc`. A record may say the file exists and what it is for, never what is in
it. The tests plant every kind of secret in every field and check that none of it reaches disk.
`solution/tests/e2e_secrets.sh` does the same end to end, in a real `claude -p` session (see `solution/evals/README.md`).

## Scenario evals

`solution/evals/run.sh` runs one two-session scenario per job in a fresh project, with the try-plugin flags, and
checks the store and the second session's answer. Results go to `solution/evals/runs.jsonl`; see
`solution/evals/README.md` for the scenarios and the latest result.

## Network calls

None.

## Layout

```
solution/.claude-plugin/plugin.json   manifest
solution/hooks/hooks.json             hook config: SessionStart, UserPromptSubmit, PreToolUse, PostToolUse(Failure), Stop
solution/scripts/                     hook scripts and the store (Python 3.9+ standard library, hook JSON on stdin)
solution/commands/, solution/skills/  slash commands and skills
solution/tests/run_tests.sh           unit tests (python3 -m unittest discover)
```
