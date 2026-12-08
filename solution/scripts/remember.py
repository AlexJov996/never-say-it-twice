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

import conditions  # noqa: E402
import enforce  # noqa: E402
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


def settle_until(rec, root):
    """Check the until condition now. Returns a note for Claude, or "". "until file src/legacy exists", saved while
    src/legacy exists, can only mean "while it exists", so it is turned around (to "file src/legacy gone"; the same
    for "contains"). Any other condition that is already true is kept, with a warning."""
    until = rec["until"]
    result = conditions.evaluate(until, root)
    if result.state == conditions.UNKNOWN and conditions.parse(until)[0] is None:
        return ('note: until "%s" is not a condition the plugin can check, so the record holds until retired by '
                "hand. Forms it checks: %s." % (result.condition, conditions.FORMS_HELP))
    if result.state != conditions.MET:
        return ""
    turned = conditions.opposite(until) if conditions.parse(until)[0] in ("exists", "contains") else None
    if turned and conditions.evaluate(turned, root).state == conditions.NOT_MET:
        rec["until"] = turned
        return ('note: until "%s" is already true now, so it was saved as until "%s": the record holds while it '
                "is so, and is retired when that changes." % (result.condition, turned))
    return ('warning: until "%s" is already true now, so the record will be retired at the next session start. If '
            "that is not what was meant, save it again with the same id and a corrected until." % result.condition)


def main(argv):
    supersedes = None
    if len(argv) >= 2 and argv[0] == "--supersedes":
        supersedes = argv[1]
    try:
        rec = complete(parse(sys.stdin.read()))
        store.validate(rec)
        root = store.project_root()
        note = settle_until(rec, root)
        rec, old = store.add_record(root, rec, supersedes=supersedes)
    except ValueError as err:
        sys.stderr.write("never-say-it-twice: record not saved: %s\n" % err)
        return 1
    print("never-say-it-twice: saved %s (%s): %s" % (rec["id"], rec["kind"], store._one_line(rec["what"], 120)))
    print("  file: .claude/memory/records/%s.md" % rec["id"])
    if old is not None:
        print(store.replaced_line(rec))
    for line in (note, enforce.enforced_on(rec, root)):
        if line:
            print("  " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
