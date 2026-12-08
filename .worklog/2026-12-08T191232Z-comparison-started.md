**Their words:**

(no new message from the person; this continues the pasted plan, Prompt 6 steps 2 and 3)

**What I did:**

- I started the comparison for opus, sonnet, haiku and fable, three runs each, in the background with nohup, logging to solution/evals/compare/last-run.log. It is still running. The first lines of the log already show runs going.
- While it runs I prepared the release, uncommitted:
  - version 1.5.0 in solution/.claude-plugin/plugin.json and .claude-plugin/marketplace.json (the README install line names no version);
  - a new CHANGELOG.md with one line per finding, F1 to F22;
  - a CHANGELOG.md line in the README's Layout block.
- I have not run summarise.py yet: it rewrites the charts, and its numbers only mean something once all four models have finished.

**Files changed:** solution/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, CHANGELOG.md, README.md (all uncommitted), this entry. The run itself appends to solution/evals/compare/results.jsonl.

**Where it stands:** not finished: waiting for the comparison. Then summarise.py, the measured section, the check against 1.4.0's "with" counts, and the release commit, if no "with" count fell.
