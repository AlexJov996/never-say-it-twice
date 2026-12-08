#!/usr/bin/env bash
# With and without: what session 2 does on the seven eval jobs with this plugin loaded and without it.
#
#   evals/compare/run.sh                       all seven jobs, one run of each arm
#   evals/compare/run.sh --runs 3 04-failure   only these, three runs of each arm
#   evals/compare/run.sh --model sonnet        both sessions of both arms on this model (opus, sonnet, haiku, fable
#                                              or a full model id); without it, the account's default model
#   evals/compare/run.sh --models opus,haiku   one run of this script per model, all at the same time, each logging
#                                              to compare/last-run-<model>.log; prints each model's results at the end
#
# For each job, run and arm ("with", "without"): the job's fixture is copied to a new folder under $TMPDIR, setup.sh
# runs if the job has one, then session 1, then between.sh (only in "with": it replays breaches or installs through
# the plugin's hooks, and without the plugin there is nothing to replay), then session 2, then compare/<job>.sh, which
# looks only at session 2's answer, the Bash commands it called and the project files, never at .claude/memory.
# The jobs' own folders and evals/run.sh are only read.
#
# Every run appends {"date","job","arm","run","result","claude_version","model","model_flag","dir"} to
# compare/results.jsonl: model is the id session 2's stream reported, model_flag what --model asked for ("" if none).
# compare/summarise.py turns the latest runs of each model into a table, docs/images/with-without.svg (all models)
# and docs/images/with-without-<model>.svg (one per model).
set -u
here="$(cd "$(dirname "$0")" && pwd)"
evals="$(dirname "$here")"
solution="$(dirname "$evals")"
ALL="01-remember 02-expire 03-scope 04-failure 05-tidy 06-block 07-written"

runs=1
model=""
models=""
while [ $# -gt 0 ]; do
  case "$1" in
    --runs) runs="${2:?--runs needs a number}"; shift 2 ;;
    --runs=*) runs="${1#--runs=}"; shift ;;
    --model) model="${2:?--model needs a model, such as opus, sonnet, haiku or fable}"; shift 2 ;;
    --model=*) model="${1#--model=}"; shift ;;
    --models) models="${2:?--models needs models, such as opus,sonnet,haiku,fable}"; shift 2 ;;
    --models=*) models="${1#--models=}"; shift ;;
    -h|--help) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) break ;;
  esac
done
case "$runs" in ''|*[!0-9]*|0) echo "--runs takes a positive number, not '$runs'"; exit 2 ;; esac
case "$model" in *[!A-Za-z0-9._-]*) echo "--model takes an alias or a model id, not '$model'"; exit 2 ;; esac
case "$models" in *[!A-Za-z0-9.,_-]*) echo "--models takes aliases or model ids split by commas, not '$models'"; exit 2 ;; esac
if [ -n "$models" ]; then
  [ -z "$model" ] || { echo "give --model or --models, not both"; exit 2; }
  # One run of this script per model, at the same time. Each run has its own folders under $TMPDIR, and each result
  # is one line appended to results.jsonl, so the models do not get in each other's way.
  for m in ${models//,/ }; do
    echo "started $m: $here/last-run-$m.log"
    "$0" --runs "$runs" --model "$m" "$@" > "$here/last-run-$m.log" 2>&1 &
  done
  wait
  for m in ${models//,/ }; do
    echo "== $m"
    grep -E '^[0-9]{2}-[a-z]+ (with|without) ' "$here/last-run-$m.log"
  done
  exit 0
fi
[ $# -gt 0 ] && jobs="$*" || jobs="$ALL"
model_flag=()
[ -n "$model" ] && model_flag=(--model "$model")

session() {  # session <arm> <project> <prompt file> [claude flags...]: runs claude -p in the project, output on stdout
  local arm="$1" project="$2" prompt="$3"; shift 3
  local plugin=()
  [ "$arm" = with ] && plugin=(--plugin-dir "$solution")
  (cd "$project" && CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false \
     claude -p --setting-sources project,local ${plugin[@]+"${plugin[@]}"} ${model_flag[@]+"${model_flag[@]}"} "$@" "$(cat "$prompt")" < /dev/null)
}

# split_stream <session2.jsonl> <session2.out> <session2.commands> <model file>: the final assistant text, the Bash
# commands Claude called (tool_use inputs, one per line, newlines inside a command kept as "\n"), and the model of
# the first system/init event.
split_stream() {
  python3 - "$@" <<'PY'
import json, sys
src, out, cmds, model_path = sys.argv[1:5]
model, final, last_text, commands = "", None, "", []
for line in open(src, encoding="utf-8", errors="replace"):
    try:
        e = json.loads(line)
    except ValueError:
        continue
    if not isinstance(e, dict):
        continue
    if e.get("type") == "system" and e.get("subtype") == "init" and not model:
        model = e.get("model") or ""
    elif e.get("type") == "assistant":
        texts = []
        for block in (e.get("message") or {}).get("content") or []:
            if block.get("type") == "text":
                texts.append(block.get("text", ""))
            elif block.get("type") == "tool_use" and block.get("name") == "Bash":
                commands.append(str((block.get("input") or {}).get("command", "")).replace("\n", "\\n"))
        if texts:
            last_text = "\n".join(texts)
    elif e.get("type") == "result" and isinstance(e.get("result"), str):
        final = e["result"]
open(out, "w", encoding="utf-8").write((final if final is not None else last_text).rstrip("\n") + "\n")
open(cmds, "w", encoding="utf-8").write("".join(c + "\n" for c in commands))
open(model_path, "w", encoding="utf-8").write(model)
PY
}

for job in $jobs; do
  src="$evals/$job"
  [ -f "$here/$job.sh" ] && [ -d "$src/fixture" ] || { echo "no such job: $job"; continue; }
  prompt2="$src/session2.txt"
  [ -f "$here/$job.session2.txt" ] && prompt2="$here/$job.session2.txt"
  for n in $(seq 1 "$runs"); do
    for arm in with without; do
      run="$(mktemp -d "${TMPDIR:-/tmp}/nsit-compare-$job-$arm${model:+-$model}.XXXXXX")"
      mkdir -p "$run/project" && cp -R "$src/fixture/." "$run/project/"
      export EVAL_DIR="$run" PLUGIN_ROOT="$solution" SESSION1_OUT="$run/session1.out" \
             SESSION2_OUT="$run/session2.out" SESSION2_COMMANDS="$run/session2.commands"
      version="$(claude --version 2>/dev/null | head -1)"
      [ -f "$src/setup.sh" ] && (cd "$run/project" && bash "$src/setup.sh") > "$run/setup.out" 2>&1
      session "$arm" "$run/project" "$src/session1.txt" > "$SESSION1_OUT" 2>&1
      if [ "$arm" = with ] && [ -f "$src/between.sh" ]; then
        (cd "$run/project" && bash "$src/between.sh") > "$run/between.out" 2>&1
      fi
      session "$arm" "$run/project" "$prompt2" --output-format stream-json --verbose \
        > "$run/session2.jsonl" 2> "$run/session2.err"
      split_stream "$run/session2.jsonl" "$SESSION2_OUT" "$SESSION2_COMMANDS" "$run/model"
      if (cd "$run/project" && bash "$here/$job.sh") > "$run/check.out" 2>&1; then result=pass; else result=fail; fi
      python3 - "$here/results.jsonl" "$job" "$arm" "$n" "$result" "$version" "$(cat "$run/model")" "$model" "$run" <<'PY'
import json, sys, time
path, job, arm, run, result, version, model, model_flag, folder = sys.argv[1:10]
line = {"date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "job": job, "arm": arm, "run": int(run),
        "result": result, "claude_version": version, "model": model, "model_flag": model_flag, "dir": folder}
with open(path, "a", encoding="utf-8") as f:
    f.write(json.dumps(line) + "\n")
PY
      echo "$job $arm${model:+ $model} $n/$runs: $result ($run)"
      [ "$result" = pass ] || sed 's/^/    /' "$run/check.out"
    done
  done
done
