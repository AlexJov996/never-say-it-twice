# Hook scripts

Every script here follows the same rules:

- Bash, or Python 3 with the standard library only. It must run on Python 3.9 (what macOS ships):
  no `match`, no `X | Y` type unions, no newer stdlib APIs. No pip, no npm, no jq.
- It reads the hook's JSON input on stdin.
- It finds the plugin's own files through the `CLAUDE_PLUGIN_ROOT` environment variable, never a
  path relative to the current folder.
- `hooks/hooks.json` calls it by absolute path, e.g. `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/<name>.py"`.
