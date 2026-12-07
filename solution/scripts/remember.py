#!/usr/bin/env python3
"""Save one record to the project memory. The record comes on stdin, as the record template (YAML frontmatter
between --- lines) or as JSON with the same fields:

    python3 "$CLAUDE_PLUGIN_ROOT/scripts/remember.py" [--supersedes <id>] <<'RECORD'
    ---
    id: dec-20261207-a1b2c3
    kind: decision
    ...
    ---
    RECORD

Fills in what can be filled (id, time), removes secrets, checks every field, writes .claude/memory/records/<id>.md,
replaces an older record about the same subject (or the one named with --supersedes), logs it and rebuilds
index.md. Prints what it did; on a bad record prints why to stderr and exits 1, so Claude can fix it.

Claude Code treats .claude/ as protected and won't let Claude write there with its own tools without asking, so
records are saved through this script instead.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import store  # noqa: E402


def parse(text):
    text = text.strip()
    if not text:
        raise ValueError("no record on stdin")
    if text.startswith("{"):
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("the JSON must be an object")
        return data
    if not text.startswith("---"):
        text = "---\n" + text + "\n---"
    elif text.count("\n---") == 0:
        text += "\n---"
    return store.parse_frontmatter(text)


def complete(data):
    rec = store._coerce(data)
    if not rec["kind"]:
        rec["kind"] = "decision"
    if not rec["source"]["when"]:
        rec["source"]["when"] = store.now_utc()
    if not rec["source"]["session"]:
        rec["source"]["session"] = os.environ.get("CLAUDE_SESSION_ID", "")
    if rec["kind"] in store.KINDS and not store._ID_RE.match(rec["id"] or ""):
        rec["id"] = store.new_id(rec["kind"], rec["what"], rec["source"]["when"], rec["source"]["session"])
    rec["status"] = rec["status"] or "active"
    return rec


def main(argv):
    supersedes = None
    if len(argv) >= 2 and argv[0] == "--supersedes":
        supersedes = argv[1]
    try:
        rec = complete(parse(sys.stdin.read()))
        store.validate(rec)
        rec, old = store.add_record(store.project_root(), rec, supersedes=supersedes)
    except ValueError as err:
        sys.stderr.write("never-say-it-twice: record not saved: %s\n" % err)
        return 1
    print("never-say-it-twice: saved %s (%s): %s" % (rec["id"], rec["kind"], store._one_line(rec["what"], 120)))
    print("  file: .claude/memory/records/%s.md" % rec["id"])
    if old is not None:
        print("  replaces %s (%s), now marked superseded" % (old["id"], store._one_line(old["what"], 80)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
