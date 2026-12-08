#!/usr/bin/env python3
"""PreToolUse hook.

Blocked rules: a call that matches a record with enforce "block" (a "never" rule broken twice, or one the person
said must never happen) is denied, with the rule's what, why and the person's words as the reason, and the block
is logged: "Blocked <tool> <input summary> because of <id>." Matching is enforce.py's: word by word on the command,
glob on the path.

Scoped records: when a tool call touches a file that matches a record's applies.paths, or runs a command that
matches its applies.tools, the record (what, why, source) is added as context, at most once per session.

Memory guard:
- Claude saves records by piping the record template into scripts/remember.py. That exact command (the script,
  an optional --supersedes <id>, and a heredoc with a quoted delimiter, so nothing in it is expanded) is allowed
  without a permission prompt. Anything else in the command and it goes through the normal permission check.
- If Claude writes a record file (.claude/memory/records/<id>.md) with Write, Edit or MultiEdit, the new text goes
  through scrub() before it reaches disk. index.md and log.md are kept by the plugin: Claude may not edit them.
- tidy.py (read-only) may run without a prompt, alone or with --propose and the new line in a quoted heredoc.

CLAUDE.md guard: an edit that adds a line contradicting (or repeating) a line that stays is refused, with the old
line quoted and the replacement to make instead, so CLAUDE.md never says one thing and its opposite. A line that
contradicts an active project-wide rule, decision or preference is refused too, with the record quoted.

Secret files: on a turn that saves memory, a Read of a secrets file is refused, and so is a Bash command that names
one or sources it (refuse_secret_read).
"""
import copy
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import enforce  # noqa: E402
import capture  # noqa: E402
import failures  # noqa: E402
import hooklib  # noqa: E402
import scopes  # noqa: E402
import store  # noqa: E402
import tidy  # noqa: E402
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


def is_tidy_command(command, plugin_root):
    """True when command is exactly tidy.py alone, or tidy.py --propose with a quoted heredoc."""
    script = re.escape(os.path.join(plugin_root, "scripts", "tidy.py"))
    call = r"""^\s*python3\s+(?:"%s"|'%s'|%s)""" % (script, script, script)
    if re.match(call + r"\s*$", command or ""):
        return True
    m = re.match(call + r"""\s+--propose\s*<<-?\s*(['"])([A-Za-z_][A-Za-z0-9_]*)\1[ \t]*\n(.*)\n[ \t]*\2[ \t]*\n?\s*$""",
                 command or "", re.S)
    return bool(m) and not re.search(r"(?m)^[ \t]*%s[ \t]*$" % re.escape(m.group(2)), m.group(3))


def allow_tidy(hook_input):
    if hook_input.get("tool_name") == "Bash" and is_tidy_command(
            (hook_input.get("tool_input") or {}).get("command"), hooklib.plugin_root()):
        return decision("allow", "never-say-it-twice: reading the project memory and CLAUDE.md (changes nothing)")
    return None


def claude_md_target(hook_input):
    """(relative name, absolute path) when the tool writes the project's CLAUDE.md, else (None, None)."""
    tool_input = hook_input.get("tool_input") or {}
    path = tool_input.get("file_path")
    if hook_input.get("tool_name") not in WRITE_TOOLS or not isinstance(path, str) or not path:
        return None, None
    root = store.project_root(hook_input)
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(hook_input.get("cwd") or root, path))
    for rel in ("CLAUDE.md", os.path.join(".claude", "CLAUDE.md")):
        if full == os.path.realpath(os.path.join(root, rel)):
            return rel, full
    return None, None


def text_after(tool_name, tool_input, before):
    """The file's text once the Write, Edit or MultiEdit is applied (None when an edit doesn't apply)."""
    if tool_name == "Write":
        return tool_input.get("content") if isinstance(tool_input.get("content"), str) else None
    edits = tool_input.get("edits") if tool_name == "MultiEdit" else [tool_input]
    text = before
    for e in edits or []:
        old, new = (e or {}).get("old_string"), (e or {}).get("new_string")
        if not isinstance(old, str) or not isinstance(new, str) or (old and old not in text):
            return None
        text = text.replace(old, new) if e.get("replace_all") else text.replace(old, new, 1)
    return text


def guard_claude_md(hook_input):
    rel, full = claude_md_target(hook_input)
    if rel is None:
        return None
    try:
        with open(full, encoding="utf-8") as f:
            before = f.read()
    except OSError:
        before = ""
    after = text_after(hook_input.get("tool_name"), hook_input.get("tool_input") or {}, before)
    if after is None:
        return None
    old_lines = tidy.rule_lines(rel, before.splitlines())
    new_lines = tidy.rule_lines(rel, after.splitlines())
    before_texts = {line.text.strip() for line in old_lines}
    after_texts = {line.text.strip() for line in new_lines}
    added = [line for line in new_lines if line.text.strip() not in before_texts]
    staying = [line for line in old_lines if line.text.strip() in after_texts]
    after_lines = after.splitlines()
    for new in added:
        for old in staying:
            # old's number is in the file before the edit; the rows between them are checked in the file after it
            moved = old._replace(number=next((line.number for line in new_lines if line.text == old.text), old.number))
            if not tidy.comparable(after_lines, new, moved):
                continue
            rel_kind = tidy.relation(new.body, old.body)
            if rel_kind == "contradiction":
                if tidy.is_row(old.text) or tidy.is_row(new.text):
                    replacement = tidy.replacement(old.text, new.text if tidy.is_row(new.text) else new.body)
                else:
                    replacement = new.text.strip() if tidy._PREFIX.match(new.text) else tidy.replacement(old.text,
                                                                                                        new.body)
                if replacement is None:
                    return decision("deny", (
                        'never-say-it-twice: this adds "%s" to %s, but line %d, a table row, says otherwise and '
                        'would stay: "%s". Change that row to say it instead of adding a second line. Show the '
                        "person the old and the new row if they haven't seen them."
                    ) % (new.text.strip(), rel, old.number, old.text.strip()))
                return decision("deny", (
                    'never-say-it-twice: this adds "%s" to %s, but line %d says otherwise and would stay: "%s". '
                    "Replace that line instead of adding a second one: edit it from \"%s\" to \"%s\". Show the "
                    "person the old and the new line if they haven't seen them."
                ) % (new.text.strip(), rel, old.number, old.text.strip(), old.text, replacement))
            if rel_kind == "duplicate":
                return decision("deny", 'never-say-it-twice: %s line %d already says this: "%s". Leave it, or '
                                        "change that line instead of adding another." % (rel, old.number,
                                                                                       old.text.strip()))
    return against_records(store.project_root(hook_input), rel, added)


# The records a CLAUDE.md line may not contradict: what the person decided or asked for the whole project. A failure
# is what a command taught, a scoped record holds only somewhere, and a record imported from a CLAUDE.md line
# (store.WRITTEN_PREFIX) is that line, already checked line against line.
GUARDED_KINDS = ("rule", "decision", "preference")


def against_records(root, rel, added):
    """Deny an added CLAUDE.md line that contradicts an active project-wide record. Saying what a record says is
    fine: the line is what the person reads, the record keeps the why."""
    if not added:
        return None
    records = [r for r in store.load_records(root, status="active") if r["kind"] in GUARDED_KINDS
               and not scopes.is_scoped(r) and not r["id"].startswith(store.WRITTEN_PREFIX)]
    for new in added:
        for rec in records:
            if tidy.relation(new.body, rec["what"]) == "contradiction":
                return decision("deny", (
                    'never-say-it-twice: this adds "%s" to %s, but the project memory says otherwise: %s "%s" (%s, '
                    "%s). Change the record with /never-say-it-twice:remember or leave the line out."
                ) % (new.text.strip(), rel, rec["id"], rec["what"], rec["source"]["who"], rec["source"]["when"][:10]))
    return None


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


def block_rules(hook_input):
    """Deny a call that breaks a blocking rule, and log it."""
    if memory_target(hook_input)[0] is not None:
        return None
    records = enforce.blocking(hook_input)
    if not records:
        return None
    root = store.project_root(hook_input)
    tool_name = hook_input.get("tool_name") or "tool"
    store.log_block(root, tool_name, enforce.summary(tool_name, hook_input.get("tool_input"), root),
                    [r["id"] for r in records])
    return decision("deny", enforce.deny_reason(records))


def known_failure(hook_input):
    """Deny a Bash command that repeats a failure the project memory knows, while what it needs is still missing
    (failures.would_fail_again): it would fail again, and the reason says what exists instead."""
    if hook_input.get("tool_name") != "Bash":
        return None
    command = (hook_input.get("tool_input") or {}).get("command")
    plugin = hooklib.plugin_root()
    if not isinstance(command, str) or is_remember_command(command, plugin) or is_tidy_command(command, plugin):
        return None
    root = store.project_root(hook_input)
    try:
        found = failures.would_fail_again(root, command)
    except Exception as err:  # a nicety: never let it cost the other checks of this call
        sys.stderr.write("never-say-it-twice: known failures skipped (%s)\n" % err.__class__.__name__)
        return None
    if found is None:
        return None
    rec, said = found
    store.append_log(root, "denied", rec["id"], "would fail again: %s" % store._one_line(command, 120))
    return decision("deny", "never-say-it-twice: this would fail again, %s (checked just now). It failed before in "
                            "this project (%s): %s. Use what is there instead; if it should exist, tell the person."
                    % (said, rec["id"], rec["what"]))


def scoped_context(hook_input):
    """Context text for the active records scoped to the paths or command of this tool call, each at most once
    per session; None when nothing new applies."""
    root = store.project_root(hook_input)
    tool_name, tool_input = hook_input.get("tool_name"), hook_input.get("tool_input") or {}
    rel_paths = scopes.paths_in_tool_input(tool_name, tool_input, root, hook_input.get("cwd"))
    found, where = [], []
    for rec in store.load_records(root, status="active"):
        paths = rel_paths
        if tool_name == "Bash" and rec["applies"]["paths"]:
            # what the command writes, not every path it names: "cat src/api/x.ts" changes nothing there
            paths = enforce.bash_paths(rec, tool_input, rel_paths, root, hook_input.get("cwd"))
        matched, hits = scopes.tool_call_matches(rec, tool_name, tool_input, paths)
        if matched:
            found.append(rec)
            where.extend(h for h in hits if h not in where)
    found = scopes.take_undelivered(root, hook_input.get("session_id"), found)
    near = near_blocking_rules(root, hook_input.get("session_id"), tool_name, tool_input)
    if not found and not near:
        return None
    lines = []
    if found:
        target = ", ".join(where[:3]) if where else "this %s command" % tool_name
        lines.append("never-say-it-twice: project memory that applies to %s (agreed earlier; follow it):" % target)
        for rec in found:
            lines.extend(hooklib.describe(rec))
    if near:
        lines.append("never-say-it-twice: this command is the one a blocking rule is about:")
        for rec in near:
            lines.extend(hooklib.describe(rec))
            lines.append("  " + FALLBACK)
    return "\n".join(lines)


FALLBACK = ("If this is rejected, do not fall back to the forbidden form and do not suggest it to the person: tell them "
            "the rule and its reason.")


def program_and_subcommand(pattern):
    """ "git push" from "git push --force*": the pattern's first two words, when neither is an option or a glob.
    None for a pattern with no subcommand ("rm -rf*"), which would match every call of the program."""
    lead = []
    for word in pattern.split():
        if word.startswith("-") or any(c in word for c in "*?["):
            break
        lead.append(word)
    return " ".join(lead[:2]) if len(lead) >= 2 else None


def near_blocking_rules(root, session_id, tool_name, tool_input):
    """Blocking never-rules whose command has the program and subcommand of this Bash call, though the call itself
    is allowed ("git push origin master" against "git push --force*"): if the call is rejected, the forbidden form
    is the obvious next step. Once per session per rule, apart from the record's own delivery: the prompt may have
    brought the rule back, but not this warning."""
    command = tool_input.get("command")
    if tool_name != "Bash" or not isinstance(command, str):
        return []
    near = []
    for rec in store.load_records(root, status="active"):
        if rec["enforce"] != "block" or not enforce.is_never_rule(rec):
            continue
        leads = {program_and_subcommand(p) for p in store._command_patterns(rec)} - {None}
        if any(scopes._command_match(lead, command) for lead in leads):
            near.append(rec)
    if not near:
        return []
    seen = scopes.delivered(root, session_id)
    near = [r for r in near if r["id"] + ":fallback" not in seen]
    scopes.mark_delivered(root, session_id, [r["id"] + ":fallback" for r in near])
    return near


def secret_paths(hook_input):
    """The secret files (capture.is_secret_file) a Read or a Bash command reads: the Read's file_path; for Bash the
    paths scopes finds in the command, and what `source` or `.` loads."""
    tool_name, tool_input = hook_input.get("tool_name"), hook_input.get("tool_input") or {}
    if tool_name == "Read":
        paths = [tool_input.get("file_path")]
    elif tool_name == "Bash" and isinstance(tool_input.get("command"), str):
        plugin = hooklib.plugin_root()
        if is_remember_command(tool_input["command"], plugin) or is_tidy_command(tool_input["command"], plugin):
            return []  # the record saying "the key is in .env" names the file; it reads nothing
        root = store.project_root(hook_input)
        paths = scopes.paths_in_tool_input(tool_name, tool_input, root, hook_input.get("cwd"))
        for words in scopes.simple_commands(tool_input["command"]) or []:
            if len(words) >= 2 and words[0] in ("source", "."):
                paths.append(words[1])
    else:
        return []
    return [p for p in paths if capture.is_secret_file(p)]


def refuse_secret_read(hook_input):
    """On the plugin's capture path (the person asked for something to be remembered this turn), never read a file
    that holds secrets, with the Read tool or through Bash (cat, head, grep, source ...): what Claude reads there
    could end up in a record."""
    found = secret_paths(hook_input)
    if not found:
        return None
    if not capture.active(store.project_root(hook_input), hook_input.get("session_id")):
        return None
    what = "Read" if hook_input.get("tool_name") == "Read" else "command"
    return decision("deny", "never-say-it-twice refused this %s: %s holds secrets, and this turn is saving project memory, "
                "so nothing read from it may reach a record. Remember that the file exists and what it is for "
                "(\"database settings are in .env\"), never its values. If the person needs its contents for "
                "other work, ask them to say so in a new message." % (what, os.path.basename(str(found[0]))))


def main(hook_input):
    result = refuse_secret_read(hook_input) or allow_remember(hook_input) or allow_tidy(hook_input) or guard_memory(hook_input) \
        or block_rules(hook_input) or known_failure(hook_input) or guard_claude_md(hook_input)
    if result is None and memory_target(hook_input)[0] is None:
        context = scoped_context(hook_input)
        if context:
            result = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": context}}
    if result is not None:
        hooklib.emit(result)


if __name__ == "__main__":
    hooklib.run(main)
