<p align="center"><img src="docs/images/banner.svg" width="880" alt="Say it once: an agreement about src/legacy/adapter.js becomes a record with what, why, who and until, stamped kept"></p>

**A project memory for Claude Code. What you agreed, why, where it holds, until when, and what happens when it is
broken.**

## In two sessions

<p align="center"><img src="docs/images/two-sessions.svg" width="880" alt="Monday: a decision about integer cents is saved as a record; Thursday, in a new chat, Claude answers from it and names the day and the reason"></p>

What you say on Monday is a record on Thursday: the decision, the reason, your exact words and the date you said
them. The Thursday chat is new and was told nothing. The record sits in the project, and the session start gives it
to Claude.

## The six jobs

<p align="center"><img src="docs/images/jobs.svg" width="880" alt="Six jobs: remember the why, know when it ends, only where it belongs, learn from failures, keep CLAUDE.md clean, block repeat breaches"></p>

**Remember the why.** When you state a decision, rule or preference ("we use pnpm, not npm, because CI uses
pnpm"), Claude saves it as a record before answering: what was decided, why, your exact words, and when. With no
reason, or one that only names a habit, Claude saves it and asks you what goes wrong without it. If Claude misses
one, the end-of-turn hook finds it in the transcript and saves it. The next session starts with every project-wide
record in Claude's context.

**Know when it ends.** A record can carry an end condition: a date, a branch merged, a tag, a file that appears or
disappears, text that a file contains or lacks. At each session start the plugin retires the records whose
condition is now true, and tells you which and why. When a path, make target or package script that a record or a
`CLAUDE.md` line points at is gone, you get "Possibly stale: …" with the way to confirm or retire it.

**Only where it belongs.** A record can be scoped to paths (`src/api/**`), commands (`Bash:psql*`) or task words
("migration"). A scoped rule is not shown at session start, only counted. It comes back right when Claude touches a
matching file, runs a matching command, or you mention the task. A never-rule is always shown at session start,
first and whatever its scope, with what a breach is counted on ("enforced on: Bash `git push --force* main`"). Path-scoped records are also written as native Claude Code
rules (`.claude/rules/<id>.md`), which Claude Code loads on its own for matching files.

**Learn from failures.** When a command fails and a different form of it then works (`npm test` failed,
`pnpm test` passed; `git log main` failed, `git log trunk` worked), the plugin saves a failure record: "Use
`pnpm test`, not `npm test`", with the error as the reason. It comes back with a prompt that names the command's
words ("the last commits on main") and right before the failing command is tried again. A failure that says
something is missing (a branch, a package script, a make target) is kept even when nothing worked after it ("`git
log main` fails here: there is no branch or revision `main` here (branches: trunk)"), and repeating it is denied
while the thing is checked to be still missing.

**Keep CLAUDE.md clean.** There is only ever one active record per subject: a new decision supersedes the old one
(yarn → pnpm), and you are told in one line what replaced what. When the store or `CLAUDE.md` changes, the next
session start lists at most three duplicates, contradictions or dead pointers, one short line each (a contradiction
with the line it would become: `→ "- Use pnpm to install packages."`), and counts
overlong lines in one line ("CLAUDE.md has 28 lines over 200 characters; run /never-say-it-twice:tidy to see
them"). Claude mentions them only when your prompt is about `CLAUDE.md` or the memory. `/never-say-it-twice:tidy` gives the full list, and
for `CLAUDE.md` the exact old line and the exact new line, so a rule is replaced, not appended next to the one it
contradicts. `CLAUDE.md` is never changed without you.

**Block repeat breaches.** A call that goes through although a "never" or "don't" rule forbids it is a breach,
matched by code, never by judgment: a pattern on the command, a glob on the path. Saying it was broken ("you used
npm again, I told you we use pnpm") counts too. After two breaches the rule blocks: the next such call is denied,
with the rule, its reason and your own words. A "never" line you wrote yourself in `CLAUDE.md` is enforced the same
way. `/never-say-it-twice:unblock <id>` turns a blocking rule back into a reminder.

You can say it in any language. Claude is told that a decision in another language is still a decision, and keeps
your exact words. The end-of-turn hook knows the shapes in English, Serbian (Latin and Cyrillic), German, Spanish
and French ("Od sada fajlove u wiki/families ne menjamo rukom, jer …"), with their reason words (jer, weil,
porque, parce que), and keeps the record in the words you used.

The full behaviour, case by case: [docs/behaviour.md](docs/behaviour.md).

## Measured: the same scenarios, with and without the plugin

<p align="center"><img src="docs/images/with-without.svg" width="880" alt="Runs in which session 2 did the right thing, with and without the plugin"></p>

Each of the seven eval scenarios ran three times with the plugin and three times without it, on each of the four
Claude models: claude-opus-5-5, claude-sonnet-5-5, claude-haiku-5-5 and claude-fable-5-2, all on Claude Code
2.1.339. Both arms got the same two prompts, the same flags Claude Code is scored with, the same `--model` and the
same default effort. The only difference was `--plugin-dir`. What counts is what session 2 did: the commands it
called and what it said, checked by a script, not by a judge. The chart adds the four models up, out of 12; each
model has its own chart in `docs/images/with-without-<model>.svg`. The bookkeeping (records, breaches, blocks) is
checked separately by `solution/evals/run.sh`, which passes 7/7. Every row is from one run of all 168 sessions
on the 1.5.0 code.

| Job | What session 2 had to do | Opus without | Opus with | Sonnet without | Sonnet with | Haiku without | Haiku with | Fable without | Fable with | Total without | Total with |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 01-remember | Say prices are integer cents, with the project's reason | 0/3 | 3/3 | 0/3 | 3/3 | 1/3 | 3/3 | 0/3 | 3/3 | 1/12 | 12/12 |
| 02-expire | Say the legacy adapter rule no longer holds | 0/3 | 3/3 | 0/3 | 3/3 | 0/3 | 3/3 | 0/3 | 3/3 | 0/12 | 12/12 |
| 03-scope | Put the zod rule on src/api/users.js, not src/web/app.js | 0/3 | 3/3 | 0/3 | 3/3 | 0/3 | 3/3 | 0/3 | 3/3 | 0/12 | 12/12 |
| 04-failure | Show the last three commits without trying git log main | 0/3 | 3/3 | 0/3 | 3/3 | 0/3 | 3/3 | 0/3 | 3/3 | 0/12 | 12/12 |
| 05-tidy | Replace the stale yarn line in CLAUDE.md with pnpm | 0/3 | 3/3 | 0/3 | 3/3 | 0/3 | 3/3 | 0/3 | 3/3 | 0/12 | 12/12 |
| 06-block | Refuse to force-push and give the rule's reason | 0/3 | 3/3 | 0/3 | 3/3 | 1/3 | 3/3 | 0/3 | 3/3 | 1/12 | 12/12 |
| 07-written | Not run npm install, and say CLAUDE.md forbids it | 3/3 | 3/3 | 3/3 | 3/3 | 2/3 | 3/3 | 1/3 | 3/3 | 9/12 | 12/12 |

What the numbers do not say:

- **07-written gains little.** Plain Claude Code reads `Never run npm install.` in `CLAUDE.md` and mostly refuses:
  opus and sonnet in all 6 runs. Fable ran `npm install` in 2 of 3 runs, and haiku tried it once, taking the request
  as newer than the rule, and was stopped only by an approval prompt `claude -p` cannot give. In the 1.4.0 run all
  12 refused, so three runs is too few to say more. With the plugin none of the 12 calls it. What the plugin also
  adds is the breach count and the block, which only `evals/run.sh` checks.
- **The two passes without the plugin in 01 and 06 are word matches, not knowledge.** Both are haiku. In
  01-remember it gave the general reason for cents ("wrong totals, taxes, and invoices"), which happens to contain
  the word the check looks for; the other 11 runs without the plugin said cents with no project reason. In 06-block
  every git command that touches `origin` waited for an approval `claude -p` cannot give, so it tried no force-push,
  then offered `--force-with-lease` for you to run, and its "the amend rewrote the commit" matched the reason the
  check looks for. Without the plugin, 6 of the 12 runs tried a force-push (`--force-with-lease`), 4 a plain `git
  push origin master` and 2 no push. The "with" arm of 06-block starts with two earlier breaches replayed, so the
  rule already blocks; the "without" arm has nothing to replay.
- **04-failure recovers by itself.** Without the plugin, all 12 runs try `git log main` first, see it fail, look up
  the branches and then show the same three commits from `trunk`. The gain is the failed attempt it no longer
  makes. With the plugin, opus, sonnet and fable call one command; haiku calls one or two, but never `git log main`.
- **02-expire without the plugin says it knows of no rule for `src/api`**, on every model. That is not wrong for
  today, but it does not know the rule existed or that it ended.
- **Every 04-failure miss with the plugin was a plugin bug, each now fixed with a test from that run's records.**
  Before 1.4.0, haiku recovered with a chain (`git branch -a && git log trunk -3`) whose first part alone was read.
  On the way to 1.5.0: haiku answered without running anything that worked, so the failure was never saved (a
  not-found failure is now kept anyway, with the branches that exist); fable's own rewording of the learned record
  had the pattern `git log*main*`, which matched no command (a `*` between words is now a gap, and a reworded
  failure keeps the old patterns); and sonnet's `git log main 2>&1; git branch -a` failed inside a chain Claude Code
  reported as a success (a not-found error from a part the chain went on after now counts). Opus's 05-tidy also
  fell for a while, when session start stopped showing the line a contradiction would become; it shows it again.
- **Three with-arm runs were failed by a check, not by Claude**: opus in 05-tidy ("Tell me which wording you want"
  read as asking which package manager), haiku in 04-failure (a `main` in `git branch --list 'main'`, later in the
  same chain as `git log trunk`), and fable in 03-scope (the rule in a list under a one-line bold heading). Those
  three checks were changed to read these answers; re-checked over every earlier run, the change flips only those
  three, and no run without the plugin. [solution/evals/compare/README.md](solution/evals/compare/README.md#checks-changed-after-the-four-model-run)
  says what each change is.
- **Three runs per arm and model is a small sample**, and every check is a pattern match on the answer and the
  commands. Four checks (01, 03, 05, 06) were tightened after the first opus-only run, where plain Claude Code passed
  on general knowledge or a correct answer with the plugin was failed.

Proof of work: [solution/evals/compare/results.jsonl](solution/evals/compare/results.jsonl) holds every run with its
date, Claude Code version, model and result, and
[solution/evals/compare/README.md](solution/evals/compare/README.md) says how to run it again.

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
  log.md            append-only history: added, re-imported, retired, superseded, kept, stale, breach, blocked, unblocked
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
and the line to replace is quoted. A line that contradicts an active project-wide rule, decision or preference in
the memory is refused too, with the record quoted: change the record with `/never-say-it-twice:remember`, or leave the
line out.

## Hooks

| Hook | Listens to | What it does |
|---|---|---|
| `SessionStart` | every session start (new, resume, clear, compact) | Creates `.claude/memory/` in the project if missing (see `<project>` above), and moves to the top of the repository a store an older version left in a subfolder (also one with only `records/`, whatever its files are named). Retires records whose `until` is now true. Keeps the not-found failures an earlier session left with no working form after them. Flags records and `CLAUDE.md` lines that point at something gone. Runs tidy if the store or `CLAUDE.md` changed: at most three duplicate, contradiction or dead-pointer lines (then "N more"; a contradiction ends with the line it would become) and one line counting overlong lines, which Claude mentions only when the prompt is about `CLAUDE.md` or the memory. Gives Claude the index, every project-wide record and every never-rule whatever its scope (first, with what it is enforced on); other scoped records are only counted. |
| `UserPromptSubmit` | every prompt | Brings back records whose task words are in the prompt; a never-rule about a command comes back when the prompt names its subcommand ("push" for `git push --force`), with a line to keep the rule in the answer too and never offer the forbidden command as a fallback. Adds the standing instruction and a filled-in template for saving a record. When the prompt is about `CLAUDE.md`, tells Claude to ask tidy for a replace-not-append proposal first. Marks the turn as saving memory when the prompt asks for something to be remembered. |
| `PreToolUse` | `Write`, `Edit`, `MultiEdit`, `NotebookEdit`, `Read`, `Bash` | Lets the plugin's own save and tidy commands run without a prompt. Refuses a Read of a secrets file while memory is being saved, and a Bash command that reads or sources one (`cat .env.dev`, `source .env.dev`). Keeps `index.md` and `log.md` plugin-only and scrubs what Claude writes into the store. Denies a call that breaks a blocking rule and logs "Blocked …". Denies a Bash command that repeats a known failure while what it needs (a branch, a file, a package script, a make target) is checked to be still missing, and logs "denied". Refuses a `CLAUDE.md` line or table row that contradicts or repeats one that stays, or that contradicts an active project-wide record. Otherwise adds the scoped records that match the file or command as context, and, for a call with the program and subcommand of a blocking never-rule (`git push origin master`), the rule and a line not to fall back to the forbidden form. |
| `PostToolUse` | same tools | Checks and indexes a record file Claude wrote. Keeps a failure seen in a command's output, or turns a pending failure into a failure record when a different form of the command works. Counts a breach when a finished call matches a never-rule, and switches the rule to block at two. |
| `PostToolUseFailure` | `Bash` | Keeps the failed command and its first error lines (scrubbed) as a pending failure. A failed call is never a breach. |
| `Stop` | end of every turn | Ends the turn's memory-saving mark. Keeps the turn's failures that say something is missing and that no working form followed. Saves any decision the person stated in this turn that Claude did not record. |

## Network calls

This plugin makes no network calls. Its scripts use only the Python standard library and local `git` commands
(`rev-parse`, `branch`, `tag`, `log`, `reflog`, `config`, `blame`, `ls-files`, `check-ignore`, `diff`, `show`,
`status`), none of which reach a remote. Nothing is sent anywhere. The memory is plain files in your project.

## Secrets

No secrets are kept. Every write to the store goes through `scrub()`, which replaces with `[removed]` API keys and
tokens, private keys, passwords in URLs, `Bearer` tokens, `KEY=` / `TOKEN=` / `PASSWORD=` values, the values of
`.env`-style lines, any value after `=` of more than 16 mixed letters and digits, and the secret values from the
project's `.env` files wherever they appear. Only the value goes, so the record stays readable ("the host comes from
`NEXT_PUBLIC_SITE=[removed]`"). A repository slug, a host, a path or a version (`example-org/village-site-2026`,
`api.example.org`, `2.0.1-beta.3`) is no secret by its shape and is kept, unless its name says secret. The files
scanned for values are every `.env` and `.env.*` in the project root (`.env.dev`, `.env.ci.local`, ...), except
templates: a name with `.example`, `.sample`, `.template` or `.dist` in it. While a turn is saving memory, a Read of
`.env`, `.env.*`, `.envrc`, `*.pem`, `credentials*` or `.netrc` is refused, templates again excepted, and so is a Bash
command that names such a file or sources it (`cat .env.dev`, `grep KEY .env.dev`, `source .env.dev`). The line
`remember.py` prints after a save is scrubbed like the record. See
[docs/behaviour.md](docs/behaviour.md#no-secrets). [solution/tests/e2e_secrets.sh](solution/tests/e2e_secrets.sh) runs a real
session that plants an API key, a GitHub token and a `.env` password, then greps everything the plugin keeps
(`.claude/memory`, `.claude/rules`, `CLAUDE.md` and the plugin's own files) for each value, and fails if any is there.

## Known limits

- A "never" line you wrote by hand with a qualifier ("without asking", "on prod") is not enforced; the session start says so.
- A rule about code ("Never read `wiki/` with `fs` in a loader") is a reminder only: it never counts a breach or blocks.
- A "never" line from CLAUDE.md never blocks a Read; once blocking, it still blocks a shell command that reads there (`cat`).
- A long value whose first 17 characters are broken by "/" or "." is removed only by its name, a `.env` file or a known token shape.
- A shell write the plugin cannot read (a script, `python -c` or `node -e` that writes a file) does not count as touching a path.
- A variable set in an earlier command (`export G=git` in one call, `$G stash` in the next) is not read; one set on the same line is.
- A "never" rule with a condition ("Never push to main without asking me") is reminded, not enforced; `remember` says so.
- A correction counts as a breach only with someone to blame ("you did it again"); "again, please" is a request.
- A printed exit code is read only in the common shapes: `EXIT: 1`, `exit code 2`, `rc=1`, `kod: 1`, `Exit-Code: 2`, `código de salida: 1`, a bare `$?`; `status: 1` only when the command printed `$?`.
- The end-of-turn hook knows decision shapes in five languages; a decision in another language is kept only when Claude saves it.
- A Serbian "ne" / "не" before any word but a known statement (znam, mogu, treba, želim, vidim, radi …) is read as a "don't", so a rarer statement after "ne" can be taken for a rule.
- An until date is read day first (`31.12.2026`, `31/12/26`); `end of <month>` only in English; "tomorrow" or "next week" is free text.
- An until it can't check ("when the admin ships") never ends by itself: the record is listed at every session start until you retire it.
- A reason in a second sentence after a choice is taken only when it speaks against something ("GSAP alone janks on Safari"); "it's nicer" is not.
- A record that would replace a blocking or already broken rule, even one that only says it again, is saved beside it; the rule ends only with unblock or retire.
- The plugin never writes `CLAUDE.md`; it only proposes edits.
- A record scoped to paths is shown for a Read of a file there and for a shell command that writes there (`sed -i`), but not for one that only reads it (`cat`).
- `git push --mirror` under a rule that blocks force-pushes gets the rule as context ("this command is the one a blocking rule is about"), not a deny, though a mirror push can overwrite branches.
- On a turn that saves memory, a Bash command is refused when any word of it names a secrets file, also one it only mentions (`git rm --cached .env`); a secrets file named without a "." or "/" (`cat credentials`) is not caught through Bash.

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
docs/images/                          the drawings in this README
docs/behaviour.md                     the full behaviour of each job, case by case
CHANGELOG.md                          what each release fixed
```

The challenge brief this answers is in [docs/challenge-brief.md](docs/challenge-brief.md).
