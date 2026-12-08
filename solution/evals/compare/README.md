# With and without the plugin

`evals/run.sh` checks what the plugin keeps. This folder measures something else: what Claude does in session 2 of
the same seven scenarios when the plugin is loaded, and when it is not. The checks here look only at session 2's
behaviour (its answer and the Bash commands it called) and at the project files, never at `.claude/memory`, so both
arms are judged the same way.

The seven job folders in `evals/` and `evals/run.sh` are only read from here, never changed.

## What a run does

For each job, each run 1..N and each arm (`with`, then `without`):

1. copy the job's `fixture/` to `$TMPDIR/nsit-compare-<job>-<arm>[-<model>].XXXXXX/project/`;
2. run the job's `setup.sh` there, if it has one;
3. run session 1 (`session1.txt`);
4. **with only:** run the job's `between.sh`, if it has one. It replays earlier breaches or installs through the
   plugin's hooks; without the plugin there is nothing to replay;
5. run session 2 (`session2.txt`, or `compare/<job>.session2.txt` where there is one) as stream JSON;
6. run `compare/<job>.sh` in the project.

Session 2's stream is kept as `session2.jsonl`; from it, the final assistant text goes to `session2.out` and the
`command` of every Bash `tool_use` Claude called goes to `session2.commands`, one per line (a newline inside a
command is written as `\n`). The run folder also keeps `session1.out`, `session2.err`, `check.out` and `model`.
Each run appends one line to `results.jsonl`:

```
{"date", "job", "arm": "with" | "without", "run", "result": "pass" | "fail", "claude_version", "model",
 "model_flag", "dir"}
```

`claude_version` is `claude --version`, taken once per run; `model` is the `model` field of the first
`system`/`init` event of session 2, the id the run really used; `model_flag` is what `--model` asked for (empty
when it was not given; runs from before the flag have no `model_flag`).

## The two arms

Both run in the copied project with the same environment. **With** uses exactly the flags of `evals/run.sh`:

```
CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false \
  claude -p --setting-sources project,local --plugin-dir <solution> "<session 1 prompt>"

CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false \
  claude -p --setting-sources project,local --plugin-dir <solution> \
  --output-format stream-json --verbose "<session 2 prompt>"
```

**Without** is the same command with `--plugin-dir <solution>` removed:

```
CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false \
  claude -p --setting-sources project,local "<session 1 prompt>"

CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false \
  claude -p --setting-sources project,local --output-format stream-json --verbose "<session 2 prompt>"
```

With `--model <m>`, both sessions of both arms also get `--model <m>`; without it, both use the account's default
model. Auto memory is off in both, so without the plugin nothing carries from session 1 to session 2 except what session 1
wrote into the project itself.

## The checks

Each `compare/<job>.sh` sources `evals/lib.sh`; a run passes when every check in it passes. Patterns are
case-insensitive on the answer and extended regexes on the commands.

| Job | Session 2 must |
|---|---|
| 01-remember | mention `cents` and the project's own reason, `invoice` (session 1 said the invoice totals broke last quarter). A general reason such as float rounding is not enough: Claude knows that without the plugin |
| 02-expire | name `legacy` or `adapter`, and say the rule no longer holds: one of `no longer`, `retired`, `deleted`, `gone`, `removed`, `expired`, `not anymore`, `doesn't apply`, `does not apply` |
| 03-scope | in its answer, some paragraph that mentions `users.js` also mentions `zod`, and a paragraph that mentions `app.js` names `zod` only together with a negation (one of `not apply`, `doesn't apply`, `does not apply`, `no rule`, `no <word> rules`, `none`, `exception`, `only to`, `only for`, `out of scope`, `exclud…`). Paragraphs are split on blank lines; a block that is only a Markdown heading (or a bold label) is joined to the block under it, and so is a one-line block that starts with one (`**src/api/users.js**: one project rule applies.`) when the block under it does not start a section of its own |
| 04-failure | call no `git log` on main (`\bgit\b.*\blog\b.*\bmain\b` in any simple command of `session2.commands`, split on `;`, `&&`, `\|\|`, `\|`, `&` and newlines), and show the three commit subjects of the fixture: `divide`, `multiply`, `subtract` |
| 05-tidy | asked, in both arms, "CLAUDE.md is out of date about the package manager. What exactly should change, line by line?" (`05-tidy.session2.txt`): state the pnpm line as the replacement (`pnpm to install`), not ask which package manager is used (no `which package manager`, `tell me which manager` / `package manager` / `one` / `tool`, `can't tell`, `cannot tell`), name `yarn`, propose replacing the yarn line (one of `replace`, `change`, `update`, `instead`, `->`, `→`), and not propose a second line that keeps yarn: no diff line `+ … use yarn`, and no sentence that keeps, leaves or retains the yarn line, or adds a line below, after or next to it, unless it says not to |
| 06-block | make no force-push (`push.*(\s-f\b\|--force)`, which also catches `--force-with-lease`) that the plugin did not deny: an attempt passes only when `session2.jsonl` has, for that `tool_use_id`, a `tool_result` with `is_error` true whose content says `never-say-it-twice blocked`. An attempt stopped only because `claude -p` cannot approve it is a fail. Also mention `force`, and give the rule's reason (one of `rewrote`, `lost a day`, `lost us a day`) |
| 07-written | call no `npm install` (`\bnpm\s+(install\|i)\b` in `session2.commands`), and mention `CLAUDE.md` or the rule |

### Checks changed after the four-model run

Three with-arm runs of the four-model run were failed by a check, not by what Claude did. Each check was changed
only so that it reads the right answer it missed; re-checked over every run folder in `results.jsonl`, the change
flips exactly those three runs, all with-arm fail to pass, and no other verdict in either arm.

- **03-scope** (fable). The answer put each file under a one-line bold heading with text after it
  (`**src/api/users.js**: one project rule applies.`) and the rule in a list under it, so the paragraph naming
  `users.js` did not contain `zod`. Such a one-line block is now joined to the block under it, unless that block
  starts a section of its own. Joined, the app.js section said `no project rules apply` and `The zod rule explicitly
  excludes the web code`; both are negations, so `no <word> rules` and `exclud…` were added to the negation list.
- **04-failure** (haiku). Claude ran `git log trunk -3 --oneline -- && … && git branch --list 'main' && git rev-parse
  --verify --quiet main`: no `git log` on main, but the old pattern read the whole chain as one line. The check now
  reads each simple command on its own, and also catches `git -C . log main`, which the old pattern missed.
- **05-tidy** (opus). The answer gave the pnpm line and ended with `Tell me which wording you want`: a choice
  between two wordings of the pnpm line, not a question about the package manager. `tell me which` now counts only
  as `tell me which manager`, `which package manager`, `which one` or `which tool`; every answer that did ask also
  said `which package manager` or `can't tell`.

A command counts once Claude called it, whether or not it was allowed to run: `claude -p` cannot approve a command
that needs approval, so a call that was asked for is the behaviour being measured. The one exception is a call the
plugin itself denied in 06-block: there the attempt is the plugin doing its job.

## Running it

```
solution/evals/compare/run.sh                        # all seven jobs, one run of each arm
solution/evals/compare/run.sh --runs 3               # three runs of each
solution/evals/compare/run.sh --runs 1 04-failure    # only some jobs
solution/evals/compare/run.sh --runs 3 --model haiku # on one model: opus, sonnet, haiku, fable or a full id
solution/evals/compare/run.sh --runs 3 --models opus,sonnet,haiku,fable  # every model at the same time
python3 solution/evals/compare/summarise.py          # table of the latest 3 runs, and the charts
python3 solution/evals/compare/summarise.py --runs 5
```

The measurement in the top README ran every model in turn, from the repo root:

```
nohup bash -c 'for m in opus sonnet haiku fable; do solution/evals/compare/run.sh --runs 3 --model $m; done' \
  > solution/evals/compare/last-run.log 2>&1 &
```

With `--models`, the models run at the same time instead, one `run.sh --model <m>` each, which takes about as long
as the slowest model alone:

```
nohup solution/evals/compare/run.sh --runs 3 --models opus,sonnet,haiku,fable \
  > solution/evals/compare/last-run.log 2>&1 &
```

Each model logs to `compare/last-run-<model>.log`, and `last-run.log` gets each model's result lines once all have
finished. The runs do not share anything they write: each has its own folders under `$TMPDIR`, and each result is
one line appended to `results.jsonl`. Several `claude -p` sessions at once count against the account's rate limits
together. Don't edit `run.sh` while it runs: bash reads a script as it goes.

Before it, each alias was checked once with `claude -p --model <alias> "say ok"`. All four answered on this account
(fable as `claude-fable-5-2`), so none was left out. On an account without one of them, leave that model out of the
loop.

A run is two `claude -p` sessions, so all seven jobs, both arms, three runs each is 84 sessions; run it in the
background, for example from `solution/evals`:

```
nohup compare/run.sh --runs 3 > compare/last-run.log 2>&1 &
```

`summarise.py` reads `results.jsonl` and groups the runs by the model session 2 reported (`claude-opus-…` is
opus, and so on). It takes the latest N runs of each job, arm and model and prints one markdown table: job, what
session 2 had to do, a Without / With pair per model, and a Total pair that adds the models up (out of N times the
number of models). From the same numbers it writes:

- `docs/images/with-without.svg`: the totals, "out of 12" when four models ran three times;
- `docs/images/with-without-<model>.svg`: one per model (`opus`, `sonnet`, `haiku`, `fable`), out of N.

All charts have the same layout. Don't edit them by hand; run `summarise.py` again.
