#!/usr/bin/env python3
"""PostToolUse hook.

After Claude writes a record file itself, take it into the store: check it, rewrite it in the standard form
(scrubbed), log it as added, supersede an older record about the same subject and rebuild index.md. If the record
can't be read, tell Claude what is wrong so it fixes the file.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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
        note += " It replaces %s (%s), now marked superseded." % (old["id"], store._one_line(old["what"], 80))
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}}


def main(hook_input):
    result = take_in_record(hook_input)
    if result is not None:
        hooklib.emit(result)


if __name__ == "__main__":
    hooklib.run(main)
