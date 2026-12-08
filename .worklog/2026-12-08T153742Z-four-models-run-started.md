**Their words:**

[pasted: a four-step spec, about 30 lines, to extend the with/without comparison to the four Claude models (opus, sonnet, haiku, fable): a --model flag in compare/run.sh, per-model grouping in summarise.py and a chart per model, start the full run in the background, fix every with-arm failure (the plugin when Claude did the wrong thing, the check when it was right in other words), at most three rounds, then rewrite the README's Measured section and commit as "The comparison on every Claude model"]

**What I did:**

- I checked each alias once with `claude -p --model <alias> "say ok"`. All four answered: opus as claude-opus-5-5, sonnet as claude-sonnet-5-5, haiku as claude-haiku-5-5, fable as claude-fable-5-2. So fable stays in.
- I added `--model` to `solution/evals/compare/run.sh`. It is passed to both sessions of both arms. Each line in `results.jsonl` also gets a `model_flag` field, and the run folders carry the model name.
- I rewrote `summarise.py` to group the latest N runs by the model session 2 reported. It prints one table, with a Without / With pair per model and a Total pair. It writes `docs/images/with-without.svg` from the totals and `with-without-<model>.svg` per model. I rendered both kinds from made-up data with headless Chrome to check the layout; nothing overlaps.
- I described the flag, the per-model charts and the alias check in `solution/evals/compare/README.md`.
- I started the full run in the background, opus then sonnet, haiku and fable, logging to `solution/evals/compare/last-run.log`.

**Files changed:** solution/evals/compare/run.sh, solution/evals/compare/summarise.py, solution/evals/compare/README.md; results.jsonl is growing as the run goes.

**Where it stands:** not finished. The full run takes well over an hour. When it ends I go through the with-arm failures, then the README's Measured section, ./check and the commit.
