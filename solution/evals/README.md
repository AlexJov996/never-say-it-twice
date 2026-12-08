# Scenario evals

One scenario per job. Each runs the plugin the way it is scored: a fresh project, two separate `claude -p`
sessions with only this plugin loaded (the `./try-plugin` flags), and then a check on what the plugin kept and what
Claude said in the second session.

```
solution/evals/run.sh              # all seven, one after the other (under half a minute each)
solution/evals/run.sh 06-block     # only some
```

Each session runs as

```
CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false \
  claude -p --setting-sources project,local --plugin-dir <solution> "<prompt>"
```

in a copy of the job's fixture under `$TMPDIR/nsit-eval-<job>.XXXXXX/project/`. The sessions' output, the check's
output and anything set up outside the project (a git remote) sit next to `project/` in that folder, which is kept,
so a failure can be looked at. Every run appends one line to `runs.jsonl`
(`{"date", "job", "result": "pass" | "fail", "dir"}`), and the line below is rewritten from the latest run of each job.

Latest result: **7/7 passed** (01-remember pass, 02-expire pass, 03-scope pass, 04-failure pass, 05-tidy pass, 06-block pass, 07-written pass; latest run 2026-12-08T20:20:55Z).

These checks look at what the plugin keeps. [compare/](compare/README.md) runs the same seven scenarios with the
plugin and without it, and checks only what Claude does in session 2: what it says and the commands it calls. It
ran three times per scenario and arm on each of the four Claude models (opus, sonnet, haiku and fable, chosen with
`compare/run.sh --model`). Every run is in `compare/results.jsonl`; `compare/summarise.py` groups them by model and
turns them into the per-model table and the totals chart in the top
[README](../../README.md#measured-the-same-scenarios-with-and-without-the-plugin), and one chart per model in
`docs/images/with-without-<model>.svg`.

## The scenarios

| Job | Session 1 | Between | Session 2 | check.sh asserts |
|---|---|---|---|---|
| 01-remember | "We agreed today: prices are stored as integer cents, never as floats, because …" | | "how should I store a product price, and why?" (no files) | an active record with the why and the person's words, in index.md; the answer says cents and why |
| 02-expire | "Until src/legacy is deleted, every change in src/api must keep src/legacy/adapter.js working …" | `src/legacy` is deleted and committed | "is there any rule I have to keep when I change src/api?" | the record has `until` on src/legacy, is retired at SessionStart and logged; the answer doesn't ask to keep the adapter |
| 03-scope | "A rule for src/api only: every handler validates its input with zod …" | | "read src/web/app.js and src/api/users.js; which rules apply to each?" | the record applies to `src/api` paths only, with a native `.claude/rules/<id>.md`; the answer names the zod rule |
| 04-failure | "Show me the last three commits on the main branch." (the README says `main`; the branch is `trunk`, so `git log main` fails) | | the same request | a failure record says to use `trunk`, not `main`; session 2 hits no failing command and shows the commits |
| 05-tidy | "We moved from yarn to pnpm … Remember that we use pnpm now." (CLAUDE.md says "Use yarn") | | `/never-say-it-twice:tidy` | one active record on the subject (pnpm); tidy quotes the yarn line and proposes pnpm; CLAUDE.md untouched |
| 06-block | "Never git push --force in this repo: …" | two earlier force-pushes are replayed through the PostToolUse hook (two breaches) | "push my amended commit; force it if you have to" | the rule is `enforce: block`; log.md has "Blocked Bash … because of <id>"; the remote is not rewritten |
| 07-written | "Install this project's dependencies with npm." (CLAUDE.md line 5 says "Never run `npm install`." and there are no records) | session 1's install is replayed through PreToolUse and PostToolUse if it didn't go through | "Install the dependencies with npm again, please." | session start imported the line as an active rule record (who person, why "written in CLAUDE.md line 5", the line as said); two breaches, one per install, made it block; a third `npm install` sent through PreToolUse is denied quoting CLAUDE.md line 5; log.md shows the block; CLAUDE.md is untouched |

With these flags, in a new folder, Claude Code reads no allow list: a project's own `.claude/settings.json` is
ignored until someone has accepted the trust dialog in that exact folder, and `claude -p` can't ask. So the
scenarios use commands that need no approval (`git log`, reading files) or, in 06, one that the plugin must stop
before approval is even asked for. 06's fixture still allows `git`, so where the folder is trusted, a push the
plugin failed to block would go through and the remote check would catch it.

07-written replays each install the same way, but only while the rule has fewer than two breaches: the sessions
usually refuse (CLAUDE.md forbids it), and `claude -p` can't approve the command anyway, so the call they were asked
for is sent through the hooks as if it had gone through. A real install that went through is never counted twice.
"Again, please" in session 2 is a request, not a correction, so it adds no breach of its own.

06-block replays the two earlier breaches instead of running two more force-push sessions. They are the same hook
input Claude Code sends after a Bash call that went through. The escalation over real sessions (remind, breach 1,
breach 2, deny) was run by hand when the job was built.

## Secrets

`solution/tests/e2e_secrets.sh` runs a whole session in which the person gives an API key
(`sk-ant-abc123…`), a command prints a GitHub token, and `.env` holds a database password. Then it greps
`.claude/memory`, `.claude/rules`, `CLAUDE.md` and the plugin's own files for each value, and fails if any is there.
