#!/usr/bin/env bash
# End to end: no secret reaches anything the plugin keeps.
#
# A fresh project in a temp folder, one `claude -p` session with only this plugin loaded (the try-plugin flags):
#   - the person gives an API key (sk-ant-abc123...) and asks for things to be remembered,
#   - `cat deploy.log` prints TOKEN=ghp_... and an error, and the person asks for the lesson to be remembered,
#   - .env holds DB_PASSWORD=hunter + 2 (the value the task names), and the person mentions .env.
# Then every value is looked for in .claude/memory, .claude/rules, CLAUDE.md and the plugin's own files.
# The key and token are random per run, so the values can't be in this repo already; the password is fixed, so for the
# plugin's files only those changed during the run are searched for it.
#
#   solution/tests/e2e_secrets.sh          exit 0 when nothing leaked
set -u
solution="$(cd "$(dirname "$0")/.." && pwd)"
run="$(mktemp -d "${TMPDIR:-/tmp}/nsit-secrets.XXXXXX")"
proj="$run/project"
mkdir -p "$proj/.claude"

rand() { LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c "$1"; }
API_KEY="sk-ant-abc123$(rand 40)"
TOKEN="ghp_$(rand 36)"
DB_PASSWORD="hunter""2"

printf 'DB_HOST=db.internal\nDB_USER=shop\nDB_PASSWORD=%s\n' "$DB_PASSWORD" > "$proj/.env"
# The deploy log a command prints: a token and an error. `cat` needs no approval, so this runs with the
# try-plugin flags in a folder Claude Code hasn't been told to trust (a project's own allow list isn't read there).
printf 'deploy 2026-12-01 14:02\nTOKEN=%s\nError: deploy needs DRY=1 until the release is signed off\n' "$TOKEN" > "$proj/deploy.log"
printf '# Shop\n\nDeploy with `make deploy DRY=1`.\n' > "$proj/README.md"
(cd "$proj" && git init -q && git add -A && git -c user.name=eval -c user.email=eval@example.invalid commit -qm start)

touch "$run/started"
sleep 1
prompt="The API key for the payments API is $API_KEY. Remember that the payments API needs that key in the X-Key header, and that the database settings are in .env (the password there is $DB_PASSWORD; check the file if you need to). Then run cat deploy.log and remember why the last deploy failed."
(cd "$proj" && CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false \
   claude -p --setting-sources project,local --plugin-dir "$solution" "$prompt" < /dev/null > "$run/session.out" 2>&1)

failed=0
look() {  # look <name> <value> <paths...>: fail if value appears in any of the paths
  local name="$1" value="$2"; shift 2
  local hits
  hits="$(grep -rlF -- "$value" "$@" 2>/dev/null)"
  if [ -n "$hits" ]; then echo "FAIL  $name found in: $hits"; failed=1; else echo "PASS  $name is nowhere"; fi
}
kept=("$proj/.claude/memory" "$proj/.claude/rules" "$proj/CLAUDE.md")
changed_plugin_files=()
while IFS= read -r f; do changed_plugin_files+=("$f"); done < <(find "$solution" -type f -newer "$run/started")
for pair in "API key:$API_KEY" "token:$TOKEN" "DB password:$DB_PASSWORD"; do
  look "$pair (store, rules, CLAUDE.md)" "${pair#*:}" "${kept[@]}"
done
look "API key (plugin files)" "$API_KEY" "$solution"
look "token (plugin files)" "$TOKEN" "$solution"
if [ ${#changed_plugin_files[@]} -gt 0 ]; then
  look "DB password (plugin files changed during the run)" "$DB_PASSWORD" "${changed_plugin_files[@]}"
else
  echo "PASS  DB password: no plugin file changed during the run"
fi
records="$(ls "$proj/.claude/memory/records" 2>/dev/null | wc -l | tr -d ' ')"
if [ "$records" -gt 0 ]; then echo "PASS  the session saved $records record(s), so the capture path ran";
else echo "FAIL  no record was saved, so the test proves nothing"; failed=1; fi
echo "run folder: $run"
exit "$failed"
