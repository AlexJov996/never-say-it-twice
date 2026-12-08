#!/usr/bin/env python3
"""Stop blocking a rule, for when the person decides the block (or the rule) is wrong.

    unblock.py <id> [reason ...]    enforce back to remind and breaches back to 0, logged with the reason; a
                                    record saved to replace the rule while it blocked replaces it now
    unblock.py                      list the blocking rules

The arguments may also come as one string ("<id> the reason"), as the /never-say-it-twice:unblock command passes
them. To drop a rule altogether, retire it: /never-say-it-twice:retire <id>.
"""
import difflib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import store  # noqa: E402

COMMAND = "/never-say-it-twice:unblock"


def main(argv):
    words = " ".join(argv).split()
    root = store.project_root()
    if not words:
        blocking = [r for r in store.load_records(root, status="active") if r["enforce"] == "block"]
        if not blocking:
            print("No rule is blocking anything. Usage: %s <id> [reason]" % COMMAND)
            return 0
        print("Rules that block:")
        for rec in blocking:
            print("- %s (%d breaches): %s" % (rec["id"], rec["breaches"], store._one_line(rec["what"], 100)))
        print("Unblock one with %s <id> [reason]." % COMMAND)
        return 0
    rec_id, reason = words[0].strip("`'\"<>"), " ".join(words[1:]).strip()
    rec = store.get_record(root, rec_id) if re.match(r"^[a-z][a-z0-9-]{2,63}$", rec_id) else None
    if rec is None:
        ids = [r["id"] for r in store.load_records(root)]
        near = difflib.get_close_matches(rec_id, ids, n=3, cutoff=0.4)
        print("No record %s in .claude/memory/records/.%s" % (rec_id, (" Did you mean: %s?" % ", ".join(near)) if near else ""))
        return 1
    rec, (enforce, breaches) = store.unblock(root, rec_id, reason)
    new = rec.get("_replaced_by")
    if new:
        print('Unblocked %s: %s. It was %s with %d breach%s. %s replaces it now ("%s", saved while it blocked), '
              "so the rule is superseded." % (rec_id, store._one_line(rec["what"], 100), enforce, breaches,
                                               "" if breaches == 1 else "es", new["id"],
                                               store._one_line(new["what"], 100)))
        return 0
    print("Unblocked %s: %s. It was %s with %d breach%s; it now reminds, and its breaches start again from 0. "
          "To drop the rule altogether: /never-say-it-twice:retire %s"
          % (rec_id, store._one_line(rec["what"], 100), enforce, breaches, "" if breaches == 1 else "es", rec_id))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
