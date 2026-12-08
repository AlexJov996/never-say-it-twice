#!/usr/bin/env bash
# Scenario evals: each job's fixture project gets two fresh Claude sessions with only this plugin loaded (the
# try-plugin flags), then check.sh asserts over the memory store and the second session's output.
#
#   evals/run.sh                 all seven jobs
#   evals/run.sh 03-scope ...    only these
#
# Each run appends {"date","job","result","dir"} to evals/runs.jsonl and updates the result line in evals/README.md.
# A job folder holds fixture/, session1.txt, session2.txt and check.sh; optional setup.sh runs in the copied project
# before session 1, between.sh between the sessions. check.sh runs in the project with SESSION1_OUT, SESSION2_OUT,
# PLUGIN_ROOT and EVAL_DIR (the run's folder, outside the project) set.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
solution="$(dirname "$here")"
ALL="01-remember 02-expire 03-scope 04-failure 05-tidy 06-block 07-written"
[ $# -gt 0 ] && jobs="$*" || jobs="$ALL"

session() {  # session <project> <prompt file> <output file>
  (cd "$1" && CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false \
     claude -p --setting-sources project,local --plugin-dir "$solution" "$(cat "$2")" < /dev/null > "$3" 2>&1)
}

for job in $jobs; do
  src="$here/$job"
  [ -f "$src/check.sh" ] || { echo "no such job: $job"; continue; }
  run="$(mktemp -d "${TMPDIR:-/tmp}/nsit-eval-$job.XXXXXX")"
  mkdir -p "$run/project" && cp -R "$src/fixture/." "$run/project/"
  export EVAL_DIR="$run" PLUGIN_ROOT="$solution" SESSION1_OUT="$run/session1.out" SESSION2_OUT="$run/session2.out"
  [ -f "$src/setup.sh" ] && (cd "$run/project" && bash "$src/setup.sh") > "$run/setup.out" 2>&1
  session "$run/project" "$src/session1.txt" "$SESSION1_OUT"
  [ -f "$src/between.sh" ] && (cd "$run/project" && bash "$src/between.sh") > "$run/between.out" 2>&1
  session "$run/project" "$src/session2.txt" "$SESSION2_OUT"
  if (cd "$run/project" && bash "$src/check.sh") > "$run/check.out" 2>&1; then result=pass; else result=fail; fi
  printf '{"date": "%s", "job": "%s", "result": "%s", "dir": "%s"}\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$job" "$result" "$run" >> "$here/runs.jsonl"
  echo "$job: $result ($run)"
  [ "$result" = pass ] || sed 's/^/    /' "$run/check.out"
done

# The latest result of each job, into README.md.
python3 - "$here" $ALL <<'PY'
import json, os, re, sys
here, jobs = sys.argv[1], sys.argv[2:]
latest = {}
for line in open(os.path.join(here, "runs.jsonl"), encoding="utf-8"):
    try:
        e = json.loads(line)
    except ValueError:
        continue
    latest[e["job"]] = e
passed = sum(1 for j in jobs if latest.get(j, {}).get("result") == "pass")
when = max((latest[j]["date"] for j in jobs if j in latest), default="never")
detail = ", ".join("%s %s" % (j, latest.get(j, {}).get("result", "not run")) for j in jobs)
line = "Latest result: **%d/%d passed** (%s; latest run %s)." % (passed, len(jobs), detail, when)
path = os.path.join(here, "README.md")
text = open(path, encoding="utf-8").read()
text = re.sub(r"^Latest result:.*$", lambda m: line, text, flags=re.M)
open(path, "w", encoding="utf-8").write(text)
print(line)
PY
