"""Shared bits for the hook scripts: read the hook input, never break a session, the record template.

Python 3.9+, standard library only.
"""
import json
import os
import sys
import time
import traceback

import conditions
import store


def read_input():
    """The hook's JSON input from stdin, or {} if there is none or it doesn't parse."""
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def plugin_root():
    return os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(main):
    """Run main(hook_input). A failing hook must never break the person's session: the error goes to stderr
    (visible with claude --debug) and the hook exits 0, as if it had nothing to say."""
    try:
        main(read_input())
    except Exception:  # noqa: BLE001 - deliberately broad, see above
        sys.stderr.write("never-say-it-twice: %s\n" % traceback.format_exc(limit=4))
    sys.stdout.flush()
    sys.exit(0)


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")


def suggested_id(kind_prefix="dec", when=None):
    when = when or store.now_utc()
    return "%s-%s-%s" % (kind_prefix, when[:10].replace("-", ""), os.urandom(3).hex())


def record_template(session_id, when=None):
    """The record template Claude fills in, with the time, session and a fresh id code already set."""
    when = when or store.now_utc()
    session = json.dumps(session_id or "")
    return "\n".join((
        "---",
        "id: " + suggested_id("dec", when),
        "kind: decision",
        'what: "<the decision, rule or fact, in one line>"',
        'why: "<the reason they gave>"',
        "source:",
        "  who: person",
        '  when: "%s"' % when,
        "  session: %s" % session,
        '  said: "<their exact words>"',
        "applies:",
        "  paths: []",
        "  tasks: []",
        "  tools: []",
        "until: never",
        "status: active",
        'superseded_by: ""',
        "breaches: 0",
        "enforce: remind",
        "---",
    ))


def remember_command(session_id, when=None):
    """The exact Bash command that saves a record: the template piped into remember.py."""
    return 'python3 "%s" <<\'RECORD\'\n%s\nRECORD' % (
        os.path.join(plugin_root(), "scripts", "remember.py"), record_template(session_id, when))


TEMPLATE_NOTES = (
    "Fields: kind is decision | rule | fact | failure | preference, and the id prefix follows it "
    "(dec | rule | fact | fail | pref; keep the date and code). "
    "Leave applies empty when it holds everywhere; fill it only when they said where, for which task or for which "
    "command it holds (a scoped record is shown only there): applies.paths: globs relative to the project's top (the folder holding .claude/memory/), like "
    "\"src/api/**\"; "
    "applies.tasks: words of the prompts it is for; "
    'applies.tools: patterns like "Bash:git push --force*" or "Edit" (matched word by word: the program and '
    "subcommand first, with any options between them passed over, so \"Bash:git stash*\" also takes "
    "\"git -C . stash\"; then each other word in order, anywhere after; for a never-rule list each spelling, like "
    '"Bash:git push --force*" and "Bash:git push -f*"). '
    "until: when it stops holding, if they said so, in a form the plugin checks at each session start (" +
    conditions.FORMS_HELP + "); else never. "
    "enforce: remind, even for a never-rule (the plugin makes it block by itself once it has been broken twice); "
    "block only when they ask for it to be blocked outright."
)


def time_since(when, now=None):
    """How long ago an ISO UTC time was, in words."""
    try:
        then = time.mktime(time.strptime(when, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return ""
    now = now if now is not None else time.mktime(time.gmtime())
    days = int((now - then) // 86400)
    return "today" if days < 1 else ("1 day ago" if days == 1 else "%d days ago" % days)


def describe(rec):
    """A record as a few lines of context: what, why, who said it and when, where it applies."""
    src = rec["source"]
    lines = ["- %s (%s): %s" % (rec["id"], rec["kind"], store._one_line(rec["what"], 200))]
    if rec["why"].strip():
        lines.append("  why: " + store._one_line(rec["why"], 200))
    said = (', said: "%s"' % store._one_line(src["said"], 200)) if src["said"].strip() else ""
    lines.append("  source: %s, %s (%s)%s" % (src["who"], src["when"], time_since(src["when"]), said))
    scope = ["%s: %s" % (label, ", ".join(rec["applies"][key]))
             for key, label in (("paths", "files"), ("tasks", "tasks"), ("tools", "commands")) if rec["applies"][key]]
    if scope:
        lines.append("  applies to " + "; ".join(scope))
    if rec["until"].strip().lower() != "never":
        lines.append("  until: " + store._one_line(rec["until"], 200))
    if rec["enforce"] == "block":
        lines.append("  enforced: actions that break it are blocked")
    return lines
