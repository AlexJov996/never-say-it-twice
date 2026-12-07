#!/usr/bin/env python3
"""PreToolUse hook.

Scoped records: when a tool call touches a file that matches a record's applies.paths, or runs a command that
matches its applies.tools, the record (what, why, source) is added as context, at most once per session.

Memory guard:
- Claude saves records by piping the record template into scripts/remember.py. That exact command (the script,
  an optional --supersedes <id>, and a heredoc with a quoted delimiter, so nothing in it is expanded) is allowed
  without a permission prompt. Anything else in the command and it goes through the normal permission check.
- If Claude writes a record file (.claude/memory/records/<id>.md) with Write, Edit or MultiEdit, the new text goes
  through scrub() before it reaches disk. index.md and log.md are kept by the plugin: Claude may not edit them.
"""
import copy
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hooklib  # noqa: E402
import scopes  # noqa: E402
import store  # noqa: E402
from scrub import scrub  # noqa: E402

WRITE_TOOLS = ("Write", "Edit", "MultiEdit")


def memory_target(hook_input):
    """("record" | "other", absolute path) when the tool writes inside .claude/memory/, else (None, path)."""
    tool_input = hook_input.get("tool_input") or {}
    path = tool_input.get("file_path")
    if hook_input.get("tool_name") not in WRITE_TOOLS or not isinstance(path, str) or not path:
        return None, None
    root = store.project_root(hook_input)
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(hook_input.get("cwd") or root, path))
    memory = os.path.realpath(store.memory_dir(root))
    if not full.startswith(memory + os.sep):
        return None, full
    rel = os.path.relpath(full, memory)
    if os.path.dirname(rel) == "records" and rel.endswith(".md"):
        return "record", full
    return "other", full


def decision(kind, reason, updated_input=None):
    out = {"hookEventName": "PreToolUse", "permissionDecision": kind, "permissionDecisionReason": reason}
    if updated_input is not None:
        out["updatedInput"] = updated_input
    return {"hookSpecificOutput": out}


def is_remember_command(command, plugin_root):
    """True when command is exactly: python3 <plugin>/scripts/remember.py [--supersedes <id>] <<'DELIM' ... DELIM"""
    script = re.escape(os.path.join(plugin_root, "scripts", "remember.py"))
    m = re.match(r"""^\s*python3\s+(?:"%s"|'%s'|%s)(?:\s+--supersedes\s+[a-z][a-z0-9-]{2,63})?\s*"""
                 r"""<<-?\s*(['"])([A-Za-z_][A-Za-z0-9_]*)\1[ \t]*\n(.*)\n[ \t]*\2[ \t]*\n?\s*$"""
                 % (script, script, script), command or "", re.S)
    if not m:
        return False
    # The heredoc must end only at its last line: an earlier line equal to the delimiter would end it early and
    # let the shell run whatever follows.
    return not re.search(r"(?m)^[ \t]*%s[ \t]*$" % re.escape(m.group(2)), m.group(3))


def allow_remember(hook_input):
    if hook_input.get("tool_name") != "Bash":
        return None
    tool_input = dict(hook_input.get("tool_input") or {})
    if not is_remember_command(tool_input.get("command"), hooklib.plugin_root()):
        return None
    session = str(hook_input.get("session_id") or "")
    if re.match(r"^[A-Za-z0-9-]{1,80}$", session):
        # remember.py fills source.session from this when the record leaves it empty (as /remember's does).
        tool_input["command"] = "CLAUDE_SESSION_ID=%s %s" % (session, tool_input["command"].lstrip())
    return decision("allow", "never-say-it-twice: saving a project memory record", tool_input)


def guard_memory(hook_input):
    kind, path = memory_target(hook_input)
    if kind is None:
        return None
    if kind == "other":
        return decision("deny", "never-say-it-twice keeps %s itself (index.md and log.md are rebuilt from "
                                "records/). Write or edit a record in .claude/memory/records/ instead."
                        % os.path.basename(path))
    tool_input = copy.deepcopy(hook_input.get("tool_input") or {})
    for key in ("content", "new_string"):
        if isinstance(tool_input.get(key), str):
            tool_input[key] = scrub(tool_input[key])
    for edit in tool_input.get("edits") or []:
        if isinstance(edit, dict) and isinstance(edit.get("new_string"), str):
            edit["new_string"] = scrub(edit["new_string"])
    return decision("allow", "never-say-it-twice: writing a project memory record (secrets removed)", tool_input)


def scoped_context(hook_input):
    """Context text for the active records scoped to the paths or command of this tool call, each at most once
    per session; None when nothing new applies."""
    root = store.project_root(hook_input)
    tool_name, tool_input = hook_input.get("tool_name"), hook_input.get("tool_input") or {}
    rel_paths = scopes.paths_in_tool_input(tool_name, tool_input, root, hook_input.get("cwd"))
    found, where = [], []
    for rec in store.load_records(root, status="active"):
        matched, hits = scopes.tool_call_matches(rec, tool_name, tool_input, rel_paths)
        if matched:
            found.append(rec)
            where.extend(h for h in hits if h not in where)
    found = scopes.take_undelivered(root, hook_input.get("session_id"), found)
    if not found:
        return None
    target = ", ".join(where[:3]) if where else "this %s command" % tool_name
    lines = ["never-say-it-twice: project memory that applies to %s (agreed earlier; follow it):" % target]
    for rec in found:
        lines.extend(hooklib.describe(rec))
    return "\n".join(lines)


def main(hook_input):
    result = allow_remember(hook_input) or guard_memory(hook_input)
    if result is None and memory_target(hook_input)[0] is None:
        context = scoped_context(hook_input)
        if context:
            result = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": context}}
    if result is not None:
        hooklib.emit(result)


if __name__ == "__main__":
    hooklib.run(main)
