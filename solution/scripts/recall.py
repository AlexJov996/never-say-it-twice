#!/usr/bin/env python3
"""Print the project memory records that match some words (every active record when no words are given).

    recall.py [--all] [words ...]

Matches the words against what, why, the exact words said, and where the record applies. Active records come
first; with --all, retired, superseded and stale ones are searched too.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import store  # noqa: E402


def haystack(rec):
    a = rec["applies"]
    return " ".join([rec["id"], rec["kind"], rec["what"], rec["why"], rec["source"]["said"], rec["until"]]
                    + a["paths"] + a["tasks"] + a["tools"]).lower()


def matches(records, words):
    words = [w.lower() for w in words if w.strip()]
    if not words:
        return records
    scored = []
    for rec in records:
        text = haystack(rec)
        topics = store.topic_words(text)
        score = sum(1 for w in words if w in text or store.topic_words(w) & topics)
        if score:
            scored.append((-score, rec["id"], rec))
    return [rec for _, _, rec in sorted(scored)]


def render(rec):
    src, a = rec["source"], rec["applies"]
    lines = ["%s · %s · %s · %s" % (rec["id"], rec["kind"], rec["status"], store.scope_words(rec)),
             "  what: " + rec["what"]]
    if rec["why"]:
        lines.append("  why: " + rec["why"])
    lines.append("  source: %s, %s, session %s" % (src["who"], src["when"], src["session"] or "-"))
    if src["said"]:
        lines.append('  said: "%s"' % store._one_line(src["said"], 400))
    for label, items in (("paths", a["paths"]), ("tasks", a["tasks"]), ("tools", a["tools"])):
        if items:
            lines.append("  %s: %s" % (label, ", ".join(items)))
    if rec["until"] != "never":
        lines.append("  until: " + rec["until"])
    if rec["superseded_by"]:
        lines.append("  superseded by: " + rec["superseded_by"])
    if rec["breaches"] or rec["enforce"] == "block":
        lines.append("  enforce: %s, breaches: %d" % (rec["enforce"], rec["breaches"]))
    return "\n".join(lines)


def main(argv):
    show_all = "--all" in argv
    words = [w for w in argv if w != "--all"]
    root = store.project_root()
    records = store.load_records(root)
    if not show_all:
        records = [r for r in records if r["status"] == "active"]
    found = matches(records, words)
    if not found:
        what = ("records matching: " + " ".join(words)) if words else "active records"
        print("No %s in %s." % (what, os.path.join(".claude", "memory", "records")))
        return
    print("\n\n".join(render(r) for r in found))


if __name__ == "__main__":
    main(sys.argv[1:])
