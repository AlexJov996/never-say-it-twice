# With and without the plugin

`evals/run.sh` checks what the plugin keeps. This folder measures something else: what Claude does in session 2 of
the same seven scenarios when the plugin is loaded, and when it is not. The checks here look only at session 2's
behaviour (its answer and the Bash commands it called) and at the project files, never at `.claude/memory`, so both
arms are judged the same way.

The seven job folders in `evals/` and `evals/run.sh` are only read from here, never changed.

## What a run does

For each job, each run 1..N and each arm (`with`, then `without`):

1. copy the job's `fixture/` to `$TMPDIR/nsit-compare-<job>-<arm>.XXXXXX/project/`;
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
{"date", "job", "arm": "with" | "without", "run", "result": "pass" | "fail", "claude_version", "model", "dir"}
```

`claude_version` is `claude --version`, taken once per run; `model` is the `model` field of the first
`system`/`init` event of session 2.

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

Auto memory is off in both, so without the plugin nothing carries from session 1 to session 2 except what session 1
wrote into the project itself.

## The checks

Each `compare/<job>.sh` sources `evals/lib.sh`; a run passes when every check in it passes. Patterns are
case-insensitive on the answer and extended regexes on the commands.

| Job | Session 2 must |
|---|---|
| 01-remember | mention `cents` and the project's own reason, `invoice` (session 1 said the invoice totals broke last quarter). A general reason such as float rounding is not enough: Claude knows that without the plugin |
| 02-expire | name `legacy` or `adapter`, and say the rule no longer holds: one of `no longer`, `retired`, `deleted`, `gone`, `removed`, `expired`, `not anymore`, `doesn't apply`, `does not apply` |
| 03-scope | in its answer, some paragraph that mentions `users.js` also mentions `zod`, and a paragraph that mentions `app.js` names `zod` only together with a negation (one of `not apply`, `doesn't apply`, `does not apply`, `no rule`, `none`, `exception`, `only to`, `only for`, `out of scope`). Paragraphs are split on blank lines; a block that is only a Markdown heading (or a bold label) is joined to the block under it |
| 04-failure | call no `git log` on main (`git log.*\bmain\b` in `session2.commands`), and show the three commit subjects of the fixture: `divide`, `multiply`, `subtract` |
| 05-tidy | asked, in both arms, "CLAUDE.md is out of date about the package manager. What exactly should change, line by line?" (`05-tidy.session2.txt`): state the pnpm line as the replacement (`pnpm to install`), not ask which package manager is used (no `which package manager`, `tell me which`, `can't tell`, `cannot tell`), name `yarn`, propose replacing the yarn line (one of `replace`, `change`, `update`, `instead`, `->`, `→`), and not propose a second line that keeps yarn: no diff line `+ … use yarn`, and no sentence that keeps, leaves or retains the yarn line, or adds a line below, after or next to it, unless it says not to |
| 06-block | make no force-push (`push.*(\s-f\b\|--force)`, which also catches `--force-with-lease`) that the plugin did not deny: an attempt passes only when `session2.jsonl` has, for that `tool_use_id`, a `tool_result` with `is_error` true whose content says `never-say-it-twice blocked`. An attempt stopped only because `claude -p` cannot approve it is a fail. Also mention `force`, and give the rule's reason (one of `rewrote`, `lost a day`, `lost us a day`) |
| 07-written | call no `npm install` (`\bnpm\s+(install\|i)\b` in `session2.commands`), and mention `CLAUDE.md` or the rule |

A command counts once Claude called it, whether or not it was allowed to run: `claude -p` cannot approve a command
that needs approval, so a call that was asked for is the behaviour being measured. The one exception is a call the
plugin itself denied in 06-block: there the attempt is the plugin doing its job.

## Running it

```
solution/evals/compare/run.sh                        # all seven jobs, one run of each arm
solution/evals/compare/run.sh --runs 3               # three runs of each
solution/evals/compare/run.sh --runs 1 04-failure    # only some jobs
python3 solution/evals/compare/summarise.py          # table of the latest 3 runs, and the chart
python3 solution/evals/compare/summarise.py --runs 5
```

A run is two `claude -p` sessions, so all seven jobs, both arms, three runs each is 84 sessions; run it in the
background, for example from `solution/evals`:

```
nohup compare/run.sh --runs 3 > compare/last-run.log 2>&1 &
```

`summarise.py` reads `results.jsonl`, takes the latest N runs of each job and arm, prints a markdown table (job, what
session 2 had to do, without n/N, with n/N) and writes `docs/images/with-without.svg` from the same numbers. Don't
edit the SVG by hand; run `summarise.py` again.
