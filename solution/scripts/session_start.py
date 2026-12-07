#!/usr/bin/env python3
"""SessionStart hook: create the memory store if it is missing, then print (as context for Claude) the full
what / why / source of every active project-wide record. Scoped records (paths, tasks or tools) are left out
entirely; scopes.py brings each one back at its moment."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hooklib  # noqa: E402
import scopes  # noqa: E402
import store  # noqa: E402

MAX_LINES = 60

STORE_LINE = (
    "The project memory lives in .claude/memory/: index.md (one line per active record), records/<id>.md (one "
    "record each) and log.md (history). Save to it only with the remember.py command given with each prompt (it "
    "writes records/<id>.md and keeps index.md and log.md); never edit those files by hand, never save a secret."
)


def build(root):
    store.ensure_store(root)
    active = store.load_records(root, status="active")
    wide = [r for r in active if not scopes.is_scoped(r)]
    scoped = len(active) - len(wide)
    out = ["# Project memory (never-say-it-twice)", STORE_LINE, ""]
    if not wide:
        out.append("No project-wide records yet." if not scoped else "No project-wide records.")
    else:
        wide.sort(key=lambda r: (store.KINDS.index(r["kind"]), r["id"]))
        out.append("Project-wide records (they hold everywhere in this project; follow them):")
        shown = 0
        for rec in wide:
            block = hooklib.describe(rec)
            if len(out) + len(block) > MAX_LINES - 2:
                break
            out.extend(block)
            shown += 1
        if shown < len(wide):
            out.append("- … %d more in .claude/memory/index.md: read it when one may matter" % (len(wide) - shown))
    if scoped:
        out.append("")
        out.append("%d more %s only to certain folders, tasks or commands; the plugin shows each one when it "
                   "applies." % (scoped, "record applies" if scoped == 1 else "records apply"))
    return "\n".join(out)


def main(hook_input):
    root = store.project_root(hook_input)
    if hook_input.get("source") in ("compact", "clear"):
        scopes.forget_delivered(root, hook_input.get("session_id"))  # the context lost what was shown
    sys.stdout.write(build(root) + "\n")


if __name__ == "__main__":
    hooklib.run(main)
