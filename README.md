# never-say-it-twice

A Claude Code plugin that gives Claude a memory of your project, so you never have to say the same thing twice.
It keeps what you agreed and why, notices when a rule no longer applies, brings each rule back only where it
belongs, learns from commands that failed, keeps `CLAUDE.md` short and free of contradictions, and blocks an action
when a written rule keeps being broken.

## What it does

**Remembers what was agreed, and why.** When you state a decision, rule or preference ("we use pnpm, not npm,
because CI uses pnpm"), Claude saves it as a record before answering: what was decided, why, your exact words, and
when. With no reason given, or one that only names a habit ("consistency"), says the rule again or says how it came
up ("the user asked"), Claude saves it and asks you what goes wrong without it. If Claude misses one, the end-of-turn hook finds it in
the transcript and saves it, with the reason when you gave one, also after a comma ("stop running pnpm build
locally, it takes 10 minutes"). The next session starts with every project-wide record in Claude's context.

You can say it in any language. Claude is told that a decision in another language is still a decision, and keeps
your exact words. The end-of-turn hook knows the shapes in English, Serbian (Latin and Cyrillic), German, Spanish
and French ("Od sada fajlove u wiki/families ne menjamo rukom, jer …"), with their reason words (jer, weil,
porque, parce que), and keeps the record in the words you used.

**Knows when a rule stops applying.** A record can carry an end condition: a date, a branch merged, a tag, a file
that appears or disappears, text that a file contains or lacks. At each session start the plugin checks them,
retires the records whose condition is now true, and tells you: "Retired `<id>`: `<what>`, because `<condition>` is
now true." It also checks what records and `CLAUDE.md` lines point at (paths, make targets, package scripts). When
one of those is gone, you get "Possibly stale: …" with the way to confirm or retire it.

**Applies a rule only where it belongs.** A record can be scoped to paths (`src/api/**`), commands
(`Bash:psql*`) or task words ("migration"). A scoped rule is never shown at session start. It comes back as context
right when Claude touches a matching file, runs a matching command, or you mention the task. Path-scoped records
are also written as native Claude Code rules (`.claude/rules/<id>.md`), which Claude Code loads on its own for
matching files.

**Learns from what went wrong.** When a command fails and a different form of it then works (`npm test` failed,
`pnpm test` passed; `git log main` failed, `git log trunk` worked), the plugin saves a failure record: "Use
`pnpm test`, not `npm test`", with the error as the reason. It comes back with a prompt that names the command's
words ("the last commits on main") and right before the failing command is tried again. A failure record Claude
saves itself, with only the command it is about, gets that command's words too. A command that ends by printing its
own non-zero exit code (`./build.sh; echo "EXIT: $?"`) counts as failed.

**Keeps the instructions clean.** There is only ever one active record per subject: a new decision supersedes the
old one, also when it picks something different (yarn → pnpm, jest → vitest), and you are told in one line what
replaced what. When the store or `CLAUDE.md` changes, a tidy pass lists duplicates, contradictions and overlong
lines. For `CLAUDE.md` it proposes the exact old line and the exact new line, so a rule is replaced, not appended
next to the one it contradicts. A table row counts like a line: "| Package manager | pnpm |" contradicts "We use
bun", is proposed as "| Package manager | bun |" (a row is only ever replaced by a row), and an appended row that
contradicts it is refused. Rows of one table are compared only when their first cell is the same. An overlong
line is split only at real sentence ends, never after initials or abbreviations ("Krsta G.", "e.g."), and every
part keeps the line's list marker and its **bold** and `code`. `CLAUDE.md` is never changed without you.

**Stops a rule being broken again.** When a call goes through that a "never" or "don't" rule forbids (matched by
code, never by judgment: a word-by-word pattern on the command, a glob on the path), it counts as a breach and is
logged with the session and what was run. After two breaches the rule blocks: the next such call is denied, with
the rule, its reason and your own words. `/never-say-it-twice:unblock <id>` turns it back into a reminder.
A rule about files is broken by a shell command that changes them as much as by an edit: `sed -i`, `>` and `>>`,
`tee`, `cp`, `mv`, `rm` or `touch` there count, while `cat`, `grep` or `git diff` only read and count nothing.
Saying it was broken counts too: a prompt like "you used npm again, I told you we use pnpm" (or "opet", "schon
wieder", "otra vez", "encore") adds a breach, logged with your words, to the one never-rule it fits. "Again" counts
only with someone to blame: "install it with npm again, please" asks, it doesn't correct. Restating a decision
("We agreed today: prices are stored as integer cents, never as floats", "As I said, ...") is no correction unless
it blames ("... and you did it again"). A question is no correction either ("Did you store it as a float
again?"), unless it says "I told you" or "how many times". A correction counts toward no rule when it fits none or
two equally. Each act counts once: a correction adds nothing when that breach was already counted since your
previous prompt, by the call that broke the rule or by a correction you just made.

A rule saved without a pattern (by the end-of-turn hook, by `remember`, or by hand) gets one from the command it
names: "Never run git stash in this repo" counts `git stash`, `git stash pop` and the rest, and stays a
project-wide rule. Script names keep their colons ("Never run `pnpm db:export`"). A branch after "to", "on" or
"onto" is part of the pattern without the preposition: "Never force-push to main" counts
`git push --force origin main` and `git push origin main --force-with-lease`, not a force-push to another branch.
It counts -f too: `git push -f origin main` and `git push -fu origin main` are force-pushes.
A rule that names no command gets one from the path it names, when that path is in the project: "Don't touch
wiki/families" counts an edit or write under `wiki/families/` (a read only when the rule says read), and a
sentence about a path that isn't there counts nothing. Rules in Serbian, German, Spanish and French are read the
same way ("Nikad ne pokreći git stash", "Nie git stash ausführen", "N'utilise jamais npm"). The pattern is never
broader than what was said. When a rule names no command or path the plugin can be sure of, `remember` says so;
when it does, `remember` says what breaches are counted on. Options are no way around a pattern:
`git -C . stash list`, `git --no-pager stash`, `git -c core.pager=cat stash` and `sudo -u root git stash` are all
`git stash`, while `git log stash` is not.

A "never" line you wrote yourself in CLAUDE.md, `.claude/CLAUDE.md` or a `.claude/rules/*.md` file is enforced
too. At session start each one that names a command ("Never run `npm install`") or a change to a path in the
project ("Don't edit anything in `src/generated/`") becomes a rule record with your line as written and the time
git blame gives it. The record's id is a hash of the line, so each line is imported once. Breaches are counted and
the second one blocks, as for any other rule. A blocked call quotes the line and its line number. When you change
or remove the line, its record is retired with that reason. A line that a record already states is not imported,
and the session start doesn't print imported rules again, because CLAUDE.md already says them. Lines the plugin
can't match ("Never commit .env") are not imported. Neither are rules files scoped to `paths:`, since those hold
only there. A line with a qualifier after the command or path is not imported either: "Never run `git push` without
asking me", "Don't run `rm -rf` outside tmp/", "Never run `pnpm db:export` in CI", "Never edit `src/generated/`
unless the schema changed". Such a line holds only sometimes, and the plugin cannot tell when. The qualifiers it
knows are words like without, unless, until, outside, except, only, before, after, while, on prod, in CI and on
main, and "directly" for a path, plus the same words in Serbian, German, Spanish and French. "In this repo" or
"here" is no qualifier. The first session start that sees such a line says once that it is not enforced. A record
imported from that line by an earlier version is retired with that reason.

## Install

From GitHub:

```
/plugin marketplace add AlexJov996/never-say-it-twice
/plugin install never-say-it-twice
```

On Claude Code 2.1.275 or later this also works in one step:
`/plugin install never-say-it-twice --marketplace AlexJov996/never-say-it-twice`.

To try it from a clone without installing, in any project:

```
claude --plugin-dir /path/to/never-say-it-twice/solution
```

`./try-plugin ~/some-project` does the same, with your own settings, plugins and auto memory left out.

Needs `python3` (3.9 or later, standard library only) and `git`.

## Commands

- `/never-say-it-twice:remember <text>`: save a record by hand.
- `/never-say-it-twice:recall [words]`: show the records that match (every active one without words).
- `/never-say-it-twice:retire <id> [reason]`: retire a record that no longer holds. `<id> keep` keeps one flagged as
  possibly stale. With no arguments it lists the stale ones.
- `/never-say-it-twice:tidy`: the full tidy report, with every proposed `CLAUDE.md` edit as old line → new line.
- `/never-say-it-twice:unblock <id> [reason]`: a blocking rule goes back to reminding, and its breach count goes back
  to 0. With no arguments it lists the blocking rules.

## What it writes, and where

Everything is written inside the project you use it in, never inside the plugin:

```
<project>/.claude/memory/
  index.md          one line per active record: id · kind · where it applies · what · who said it (rebuilt)
  records/<id>.md   one record per file: frontmatter, then a short readable note
  log.md            append-only history: added, retired, superseded, stale, breach, blocked, unblocked
<project>/.claude/rules/<id>.md   a native Claude Code rule for each active record scoped to paths
```

`<project>` is the folder Claude was started in when that folder is plainly a project: it holds `.git`, `.claude/`
or `CLAUDE.md`. So a project with no `.git` of its own that sits inside another checkout keeps its own store. A
folder with none of those is a subfolder: `<project>` is then the top of its git repository (the nearest folder
above with `.git`), so a session started in `web/` and one started at the top share one store. With no git above,
it is the folder Claude was started in. Your home folder and `/` are never taken from below. A store an older
version left in a subfolder is moved to the top at the next session start, its paths made relative to the top
(`src/**` becomes `web/src/**`); both logs say so.

A record holds `id`, `kind` (decision | rule | fact | failure | preference), `what`, `why`, `source` (who:
person | claude | tool-output; by: the names the words attribute it to, "Priya decided" or "per Mira", else the
project's `git config user.name`, empty without one; when; session; the exact words said), `applies` (paths, tasks,
tools; empty means everywhere), `until` (an end condition, or `never`), `status` (active | retired | superseded |
stale), `superseded_by`, `breaches` and `enforce` (remind | block). A retired or superseded record keeps its file,
so the history stays readable. Its `.claude/rules` file is removed. The plugin only touches rule files that carry
its marker line.

Per-session files (`.delivered/`, `.pending/`, `.capture/`, `.prompts/`, `.seen`, `.tidy`, `.lock`) sit in `.claude/memory/` and
are kept out of git by the store's own `.gitignore`.

**`CLAUDE.md` changes are only ever proposed.** The plugin never writes to `CLAUDE.md`. It proposes edits as exact
old line → new line. If Claude tries to add a line that contradicts or repeats one that stays, the edit is refused
and the line to replace is quoted.

**No secrets are kept.** Every write goes through `scrub()`. It replaces the following with `[removed]`:

- API keys and tokens;
- private keys;
- passwords in URLs, `Bearer` tokens and `KEY=` / `TOKEN=` / `PASSWORD=` values;
- `.env`-style lines;
- any line with `=` followed by more than 16 mixed letters and digits;
- the secret values from the project's `.env` files, wherever they appear.

While a turn is saving memory, a Read of `.env*`, `*.pem`, `credentials*` or `.netrc` is refused.

## Hooks

| Hook | Listens to | What it does |
|---|---|---|
| `SessionStart` | every session start (new, resume, clear, compact) | Creates `.claude/memory/` in the project if missing (see `<project>` above), and moves to the top of the repository a store an older version left in a subfolder. Retires records whose `until` is now true. Flags records and `CLAUDE.md` lines that point at something gone. Runs tidy if the store or `CLAUDE.md` changed (at most ten lines). Gives Claude the index and every project-wide record. |
| `UserPromptSubmit` | every prompt | Brings back records whose task words are in the prompt. Adds the standing instruction and a filled-in template for saving a record. When the prompt is about `CLAUDE.md`, tells Claude to ask tidy for a replace-not-append proposal first. Marks the turn as saving memory when the prompt asks for something to be remembered. |
| `PreToolUse` | `Write`, `Edit`, `MultiEdit`, `NotebookEdit`, `Read`, `Bash` | Lets the plugin's own save and tidy commands run without a prompt. Refuses a Read of a secrets file while memory is being saved. Keeps `index.md` and `log.md` plugin-only and scrubs what Claude writes into the store. Denies a call that breaks a blocking rule and logs "Blocked …". Refuses a `CLAUDE.md` line or table row that contradicts or repeats one that stays. Otherwise adds the scoped records that match the file or command as context. |
| `PostToolUse` | same tools | Checks and indexes a record file Claude wrote. Keeps a failure seen in a command's output, or turns a pending failure into a failure record when a different form of the command works. Counts a breach when a finished call matches a never-rule, and switches the rule to block at two. |
| `PostToolUseFailure` | `Bash` | Keeps the failed command and its first error lines (scrubbed) as a pending failure. A failed call is never a breach. |
| `Stop` | end of every turn | Ends the turn's memory-saving mark. Saves any decision the person stated in this turn that Claude did not record. |

## Network calls

This plugin makes no network calls. Its scripts use only the Python standard library and local `git` commands
(`rev-parse`, `branch`, `tag`, `log`, `reflog`, `config`, `blame`, `ls-files`, `check-ignore`, `diff`, `show`,
`status`), none of which reach a remote. Nothing is sent anywhere. The memory is plain files in your project.

## Tests and evals

```
solution/tests/run_tests.sh                   unit tests (PYTHON=/usr/bin/python3 for another interpreter)
solution/tests/e2e_secrets.sh                 one real claude -p session; fails if a key, token or password leaked
solution/evals/run.sh [01-remember ...]       one two-session scenario per job, with the try-plugin flags
claude plugin validate solution && ./check    manifest and hand-in checks
```

The unit tests need nothing but Python 3.9+. The end-to-end test and the evals need `claude` and run real
sessions, under half a minute per scenario. Each eval copies a small fixture project to a temp folder. It runs two
fresh sessions there, then checks the store and the second session's answer. Every run adds a line to
`solution/evals/runs.jsonl`. The scenarios and the latest result are in
[solution/evals/README.md](solution/evals/README.md).

## Layout

```
solution/.claude-plugin/plugin.json   manifest
solution/hooks/hooks.json             the six hooks above
solution/scripts/                     hook scripts and the store (hook JSON on stdin, plugin root from CLAUDE_PLUGIN_ROOT)
solution/commands/                    the slash commands
solution/tests/, solution/evals/      unit tests, the end-to-end secrets test, scenario evals
```

The challenge brief this answers is in [docs/challenge-brief.md](docs/challenge-brief.md).
