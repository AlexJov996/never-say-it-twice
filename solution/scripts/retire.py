#!/usr/bin/env python3
"""Retire a project memory record, or keep one that was flagged as possibly stale.

    retire.py <id> [reason ...]     the record no longer holds: status retired, its .claude/rules file removed,
                                    the reason logged. The record file stays.
    retire.py <id> keep             it still holds: back to active, and what the stale check missed is noted so
                                    it is not flagged for that again
    retire.py                       list the records flagged as possibly stale

The arguments may also come as one string ("<id> the reason"), as the /never-say-it-twice:retire command passes
them.
"""
import difflib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import stale  # noqa: E402
import store  # noqa: E402

COMMAND = "/never-say-it-twice:retire"
_KEEP = {"keep", "--keep", "confirm", "confirmed", "keep it", "it still holds", "still holds", "still applies"}


def kept_refs(root, rec_id):
    """What the person said to keep the record despite (from log.md "kept" lines)."""
    path = os.path.join(store.memory_dir(root), "log.md")
    out = set()
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^- \S+ kept %s: still holds although (.*) (?:is|are) gone$" % re.escape(rec_id),
                             line.strip())
                if m:
                    out.update(p.strip() for p in m.group(1).split(" | ") if p.strip())
    except OSError:
        pass
    return out


def missing_for(root, rec, project=None):
    """[(ref, sentence)] for what the record points at that is gone, minus what the person kept it despite."""
    project = project or stale.Project(root, seen_file=os.path.join(store.memory_dir(root), ".seen"))
    return stale.missing(stale.record_references(rec, root), project, skip=kept_refs(root, rec["id"]))


def list_stale(root):
    flagged = store.load_records(root, status="stale")
    if not flagged:
        print("No records are flagged as possibly stale. Usage: %s <id> [reason]  |  %s <id> keep" % (COMMAND, COMMAND))
        return 0
    print("Possibly stale records:")
    for rec in flagged:
        print("- %s: %s" % (rec["id"], store._one_line(rec["what"], 100)))
    print("Retire one with %s <id> [reason], or keep it with %s <id> keep." % (COMMAND, COMMAND))
    return 0


def main(argv):
    words = " ".join(argv).split()
    root = store.project_root()
    if not words:
        return list_stale(root)
    rec_id, reason = words[0].strip("`'\"<>"), " ".join(words[1:]).strip()
    rec = store.get_record(root, rec_id) if re.match(r"^[a-z][a-z0-9-]{2,63}$", rec_id) else None
    if rec is None:
        ids = [r["id"] for r in store.load_records(root)]
        near = difflib.get_close_matches(rec_id, ids, n=3, cutoff=0.4)
        print("No record %s in .claude/memory/records/.%s" % (rec_id, (" Did you mean: %s?" % ", ".join(near)) if near else ""))
        return 1
    what = store._one_line(rec["what"], 100)
    if reason.lower().rstrip(".!") in _KEEP:
        gone = [ref.value for ref, _ in missing_for(root, rec)]
        if rec["status"] not in ("active", "stale"):
            print("%s is %s, not stale: nothing to keep." % (rec_id, rec["status"]))
            return 1
        if gone:
            store.append_log(root, "kept", rec_id, "still holds although %s %s gone"
                             % (" | ".join(gone), "is" if len(gone) == 1 else "are"))
        if rec["status"] == "stale":
            store.update_field(root, rec_id, "status", "active")
            print("Kept %s: %s. It is active again%s." % (rec_id, what, (", and won't be flagged for %s again"
                                                                    % ", ".join(gone)) if gone else ""))
        else:
            print("%s is active: nothing to change." % rec_id)
        return 0
    if rec["status"] in ("retired", "superseded"):
        print("%s is already %s: %s" % (rec_id, rec["status"], what))
        return 0
    store.retire(root, rec_id, reason or "retired by hand")
    print("Retired %s: %s%s. The record stays in .claude/memory/records/%s.md; it is no longer shown or applied."
          % (rec_id, what, (" (%s)" % reason) if reason else "", rec_id))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
