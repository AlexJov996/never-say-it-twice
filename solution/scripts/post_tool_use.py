#!/usr/bin/env python3
"""PostToolUse hook.

After Claude writes a record file itself, take it into the store: check it, rewrite it in the standard form
(scrubbed), log it as added, supersede an older record about the same subject and rebuild index.md. If the record
can't be read, tell Claude what is wrong so it fixes the file.

Breaches: when a call went through (PostToolUse) and matches an active "never" / "don't" record by its
applies.tools or applies.paths, the record's breaches go up by one, logged with the session and what was run.
At two, its enforce becomes "block" and the PreToolUse hook denies the next such call (see enforce.py).

Also, on Bash (PostToolUse and PostToolUseFailure, which is what Claude Code sends when a command exits non-zero):
learn from a failing command once a different form of it works (see failures.py).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import enforce  # noqa: E402
import failures  # noqa: E402
import hooklib  # noqa: E402
import pre_tool_use  # noqa: E402
import store  # noqa: E402


def take_in_record(hook_input):
    kind, path = pre_tool_use.memory_target(hook_input)
    if kind != "record" or not os.path.isfile(path):
        return None
    root = store.project_root(hook_input)
    try:
        rec, old, is_new = store.register_written(root, path)
    except ValueError as err:
        return {"decision": "block",
                "reason": "never-say-it-twice: the record %s can't be read: %s. Rewrite it from the record "
                          "template (YAML frontmatter between --- lines)." % (os.path.basename(path), err)}
    note = "never-say-it-twice: %s record %s." % ("saved" if is_new else "updated", rec["id"])
    if old is not None:
        note += " " + store.replaced_line(rec)
    if store.kept_line(rec):
        note += " " + store.kept_line(rec)
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}}


def learn_from_bash(hook_input):
    """PostToolUseFailure on Bash: keep the failure as pending. PostToolUse on Bash: if stderr shows a failure, the
    same; otherwise see whether this success shows how a pending failure should have been done."""
    if hook_input.get("tool_name") != "Bash":
        return None
    root = store.project_root(hook_input)
    command = (hook_input.get("tool_input") or {}).get("command")
    session_id = hook_input.get("session_id")
    if hook_input.get("hook_event_name") == "PostToolUseFailure":
        if not hook_input.get("is_interrupt"):
            failures.save_pending(root, command, hook_input.get("error") or "", session_id)
        return None
    response = hook_input.get("tool_response") or {}
    if failures.failed_in_output(response, command):
        output = (response.get("stderr") or "") + "\n" + (response.get("stdout") or "")
        failures.save_pending(root, command, output, session_id)
        return None
    chained = failures.missing_in_chain(root, response, command)
    if chained:  # a part failed and the chain went on: keep it; a later part may be the working form
        failures.save_pending(root, chained[0], chained[1], session_id)
    learned = failures.learn_from_success(root, command, session_id)
    if not learned:
        return None
    note = " ".join(("never-say-it-twice learned from the failure and saved %s: %s. %s" % (
        r["id"], r["what"], store.replaced_line(r))).strip() for r in learned)
    return {"hookSpecificOutput": {"hookEventName": hook_input.get("hook_event_name") or "PostToolUse",
                                   "additionalContext": note}}


def count_breaches(hook_input):
    """A note for Claude about each never-rule this call broke, or None."""
    if pre_tool_use.memory_target(hook_input)[0] is not None:
        return None
    command = (hook_input.get("tool_input") or {}).get("command")
    root_plugin = hooklib.plugin_root()
    if hook_input.get("tool_name") == "Bash" and (pre_tool_use.is_remember_command(command, root_plugin)
                                                  or pre_tool_use.is_tidy_command(command, root_plugin)):
        return None
    broken = enforce.breaches(hook_input)
    return enforce.breach_note(broken) if broken else None


def main(hook_input):
    result = learn_from_bash(hook_input) or take_in_record(hook_input)
    note = count_breaches(hook_input)
    if note:
        if result is None:
            result = {"hookSpecificOutput": {"hookEventName": hook_input.get("hook_event_name") or "PostToolUse",
                                             "additionalContext": note}}
        elif "hookSpecificOutput" in result:
            out = result["hookSpecificOutput"]
            out["additionalContext"] = (out.get("additionalContext", "") + "\n" + note).strip()
        else:
            result["reason"] = (result.get("reason", "") + "\n" + note).strip()
    if result is not None:
        hooklib.emit(result)


if __name__ == "__main__":
    hooklib.run(main)
