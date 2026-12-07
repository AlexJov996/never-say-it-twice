#!/usr/bin/env python3
"""SessionStart hook: create the memory store if it is missing, then print (as context for Claude) the index and
the full what / why / source of every active project-wide record. Records scoped to paths are left out here; they
come back at their moment."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hooklib  # noqa: E402
import store  # noqa: E402

MAX_LINES = 60
MAX_INDEX_LINES = 20

STORE_LINE = (
    "The project memory lives in .claude/memory/: index.md (one line per active record), records/<id>.md (one "
    "record each) and log.md (history). Save to it only with the remember.py command given with each prompt (it "
    "writes records/<id>.md and keeps index.md and log.md); never edit those files by hand, never save a secret."
)


def record_block(rec):
    src = rec["source"]
    lines = ["- %s (%s): %s" % (rec["id"], rec["kind"], store._one_line(rec["what"], 200))]
    if rec["why"].strip():
        lines.append("  why: " + store._one_line(rec["why"], 200))
    said = (' said: "%s"' % store._one_line(src["said"], 200)) if src["said"].strip() else ""
    lines.append("  source: %s, %s (%s)%s" % (src["who"], src["when"], hooklib.time_since(src["when"]), said))
    scope = [s for s in (", ".join(rec["applies"]["tasks"]) and "tasks: " + ", ".join(rec["applies"]["tasks"]),
                         ", ".join(rec["applies"]["tools"]) and "tools: " + ", ".join(rec["applies"]["tools"])) if s]
    if scope:
        lines.append("  applies to " + "; ".join(scope))
    if rec["until"].strip().lower() != "never":
        lines.append("  until: " + store._one_line(rec["until"], 200))
    if rec["enforce"] == "block":
        lines.append("  enforced: actions that break it are blocked")
    return lines


def build(root):
    store.ensure_store(root)
    active = store.load_records(root, status="active")
    out = ["# Project memory (never-say-it-twice)", STORE_LINE, ""]
    if not active:
        out.append("No records yet.")
        return "\n".join(out)
    active.sort(key=lambda r: (store.KINDS.index(r["kind"]), r["id"]))
    out.append("Index (%d active):" % len(active))
    for rec in active[:MAX_INDEX_LINES]:
        out.append("- %s · %s · %s · %s" % (rec["id"], rec["kind"], store.scope_words(rec), store._one_line(rec["what"], 90)))
    if len(active) > MAX_INDEX_LINES:
        out.append("- … %d more in .claude/memory/index.md" % (len(active) - MAX_INDEX_LINES))
    wide = [r for r in active if not r["applies"]["paths"]]
    if wide:
        out.append("")
        out.append("Project-wide records (they hold everywhere in this project; follow them):")
        shown = 0
        for rec in wide:
            block = record_block(rec)
            if len(out) + len(block) > MAX_LINES - 1:
                break
            out.extend(block)
            shown += 1
        if shown < len(wide):
            out.append("- … %d more: read .claude/memory/records/ when one may matter" % (len(wide) - shown))
    return "\n".join(out)


def main(hook_input):
    sys.stdout.write(build(store.project_root(hook_input)) + "\n")


if __name__ == "__main__":
    hooklib.run(main)
