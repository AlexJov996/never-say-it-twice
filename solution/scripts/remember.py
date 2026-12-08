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
narrows a never-rule's Bash patterns to the branch or target its sentence names ("Never force-push to main"
saved with "Bash:git push --force*" is kept as "Bash:git push --force* main"), replaces an older record about the
same subject (or the one named with --supersedes), logs it and rebuilds index.md. A rule that blocks (or a
never-rule already broken) is not replaced: the record is saved beside it, and the block ends only when the person
runs /never-say-it-twice:unblock (the new record replaces it then) or retires it. Prints what it did; on a bad record prints why to stderr and exits 1, so Claude can fix it.

Claude Code treats .claude/ as protected and won't let Claude write there with its own tools without asking, so
records are saved through this script instead.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import conditions  # noqa: E402
import enforce  # noqa: E402
import hooklib  # noqa: E402
import store  # noqa: E402
from scrub import env_secrets, scrub  # noqa: E402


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
    if rec["source"]["who"] == "person" and not rec["source"]["by"]:
        rec["source"]["by"] = hooklib.git_user_name(store.project_root())
    if rec["kind"] in store.KINDS and not store._ID_RE.match(rec["id"] or ""):
        rec["id"] = store.new_id(rec["kind"], rec["what"], rec["source"]["when"], rec["source"]["session"])
    rec["status"] = rec["status"] or "active"
    return rec


def settle_until(rec, root):
    """Check the until condition now. Returns a note for Claude, or "". A date in any form ("do 31.12.2026", "end of
    January") is saved as "after YYYY-MM-DD" (conditions.normalize). Free text ("when the admin ships") is kept as
    written: the record is listed at every session start with it until retired by hand. "until file src/legacy
    exists", saved while src/legacy exists, can only mean "while it exists", so it is turned around (to "file
    src/legacy gone"; the same for "contains"). Any other condition that is already true is kept, with a warning."""
    written = rec["until"]
    until = rec["until"] = conditions.normalize(written)
    saved_as = ('note: until "%s" was saved as until "%s".' % (" ".join(written.split()), until)
                if until != " ".join(written.split()) else "")
    result = conditions.evaluate(until, root)
    if result.state == conditions.UNKNOWN and conditions.parse(until)[0] is None:
        return ("until: %s: not checkable; the record will be listed at session start with that condition until you "
                "retire it. Forms the plugin checks: %s." % (until, conditions.FORMS_HELP))
    if result.state != conditions.MET:
        return saved_as
    turned = conditions.opposite(until) if conditions.parse(until)[0] in ("exists", "contains") else None
    if turned and conditions.evaluate(turned, root).state == conditions.NOT_MET:
        rec["until"] = turned
        return ('note: until "%s" is already true now, so it was saved as until "%s": the record holds while it '
                "is so, and is retired when that changes." % (result.condition, turned))
    return (saved_as + (" " if saved_as else "") +
            'warning: until "%s" is already true now, so the record will be retired at the next session start. If '
            "that is not what was meant, save it again with the same id and a corrected until." % result.condition)


# A why that names only a habit says nothing about what goes wrong without the rule.
_HABIT_WORDS = frozenset("""
    consistency consistent convention conventions conventional best practice practices cleaner clean standard
    standards standardisation standardization style tidier tidy nicer neater
""".split())
_FILLER = frozenset("for the a an it its it's is of sake more just our to keep be".split())
# A why that only says how the rule came up.
_HOW_IT_CAME_UP = re.compile(
    r"^(?:(?:because|since)\s+)?(?:(?:the\s+)?(?:user|person|client|team|boss|lead)|they|he|she|i|we|someone)\s+"
    r"(?:asked|requested|said(?:\s+so)?|told\s+(?:me|us)|wanted|wants|mentioned|insisted)"
    r"(?:\s+(?:for\s+it|for\s+this|for\s+that|it|this|that|so|to|me\s+to|us\s+to))?$"
    r"|^(?:it|this|that)\s+(?:happened|came\s+up|occurred)\s+(?:twice|again|before|more\s+than\s+once|"
    r"a\s+few\s+times|three\s+times|\d+\s+times)$"
    r"|^(?:as\s+)?(?:requested|asked|instructed|told)$", re.I)
REASON_KINDS = ("decision", "rule", "preference")


def _stems(words):
    """Words without an -ing, -ed or -s ending, so "edited" and "edit" are one word."""
    out = set()
    for word in words:
        for ending in ("ing", "ed", "es", "s"):
            if word.endswith(ending) and len(word) - len(ending) >= 3:
                word = word[:-len(ending)]
                break
        out.add(word)
    return out


def reason_note(rec):
    """One line asking for a better why, when the record's why says nothing about what goes wrong without it: empty,
    a habit word only ("consistency"), the what said again, or only how the rule came up ("the user asked"). ""
    for a good why, and for failures and facts, whose why is an error or not needed."""
    if rec["kind"] not in REASON_KINDS:
        return ""
    why = " ".join(rec["why"].split()).strip(" .!")
    words = [w for w in re.findall(r"[a-z']+", why.lower()) if w not in _FILLER]
    why_topic, what_topic = _stems(store.topic_words(why)), _stems(store.topic_words(rec["what"]))
    if not why:
        weak = "it has no why yet"
    elif words and all(w in _HABIT_WORDS for w in words):
        weak = 'its why ("%s") only names a habit' % why
    elif len(why_topic & what_topic) >= 3 and not why_topic - what_topic:
        weak = 'its why ("%s") says the what again' % store._one_line(why, 60)
    elif _HOW_IT_CAME_UP.match(why):
        weak = 'its why ("%s") only says how the rule came up' % why
    else:
        return ""
    return ("note: %s. Ask the person what goes wrong without this rule (what breaks, fails or costs time), then save "
            "it again with the same id and that as the why." % weak)


def main(argv):
    supersedes = None
    if len(argv) >= 2 and argv[0] == "--supersedes":
        supersedes = argv[1]
    root = store.project_root()
    secrets = env_secrets(root)

    def say(line, stream=sys.stdout):
        # The record on disk is scrubbed of the project's .env values too (store._write_text); what is echoed here
        # must be as well, or the value the record left out is printed into the session.
        stream.write(scrub(line, secrets) + "\n")

    try:
        rec = complete(parse(sys.stdin.read()))
        store.validate(rec)
        note = settle_until(rec, root)
        narrowed = enforce.narrow_to_what(rec)
        rec, old = store.add_record(root, rec, supersedes=supersedes)
    except ValueError as err:
        say("never-say-it-twice: record not saved: %s" % err, sys.stderr)
        return 1
    say("never-say-it-twice: saved %s (%s): %s" % (rec["id"], rec["kind"], store._one_line(rec["what"], 120)))
    say("  file: .claude/memory/records/%s.md" % rec["id"])
    if old is not None:
        say(store.replaced_line(rec))
    if store.kept_line(rec):
        say(store.kept_line(rec))
    if narrowed:
        say("  narrowed to what you said: %s (the sentence names %s; the patterns did not)"
            % (", ".join(narrowed), " and ".join(enforce.target_words(rec))))
    for line in (note, enforce.enforced_on(rec, root), reason_note(rec)):
        if line:
            say("  " + line)
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
