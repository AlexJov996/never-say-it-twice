#!/usr/bin/env python3
"""SessionStart hook: create the memory store if it is missing, then print (as context for Claude) the full
what / why / source of every active project-wide record, and of every active never-rule whatever its scope, with
what it is enforced on (never-rules first). Other scoped records (paths, tasks or tools) are only counted; scopes.py
brings each one back at its moment.

Before that, it checks what may have changed since the last session:
- a record whose `until` condition is now true is retired (the record file stays; its rule file goes);
- a record that points at a path, script, make target or command that is no longer there is marked stale;
- tidy's findings, one short line each without the edit (that stays in /never-say-it-twice:tidy): the CLAUDE.md
  lines that point at something gone (every time; CLAUDE.md is never changed here) and, when a record or CLAUDE.md
  changed since the last time, duplicates and contradictions; three at most, then an "N more" line; and one line
  that counts the long lines.
Claude is told to mention these only when the person's prompt is about CLAUDE.md or the project memory."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import conditions  # noqa: E402
import failures  # noqa: E402
import enforce  # noqa: E402
import hooklib  # noqa: E402
import retire  # noqa: E402
import scopes  # noqa: E402
import stale  # noqa: E402
import store  # noqa: E402
import tidy  # noqa: E402
import written  # noqa: E402

MAX_LINES = 60
MAX_NOTICES = 8

STORE_LINE = (
    "The project memory lives in .claude/memory/: index.md (one line per active record), records/<id>.md (one "
    "record each) and log.md (history). Save to it only with the remember.py command given with each prompt (it "
    "writes records/<id>.md and keeps index.md and log.md); never edit those files by hand, never save a secret."
)


def retire_due(root):
    """Retire every active record whose until condition is now true. One line per record retired."""
    lines = []
    for rec in store.load_records(root, status="active"):
        result = conditions.evaluate(rec["until"], root)
        if result.state == conditions.MET:
            store.retire(root, rec["id"], "until %s: now true" % result.condition)
            lines.append("Retired %s: %s, because %s is now true."
                         % (rec["id"], store._one_line(rec["what"], 100), result.condition))
    return lines


def check_stale(root, project):
    """Flag records that point at something no longer there; a record flagged before whose references are all back
    is made active again. One line per record."""
    lines = []
    for rec in store.load_records(root):
        if rec["status"] not in ("active", "stale") or rec["id"].startswith(store.WRITTEN_PREFIX):
            continue  # an imported never-line: its CLAUDE.md line is checked by stale_claude_md
        gone = retire.missing_for(root, rec, project)
        if not gone:
            if rec["status"] == "stale" and rec["id"] in store.logged_ids(root, "stale"):
                store.update_field(root, rec["id"], "status", "active")
                store.append_log(root, "restored", rec["id"], "what it points at is there again")
            continue
        sentences = "; ".join(sentence for _, sentence in gone)
        if rec["status"] == "active":
            store.retire(root, rec["id"], sentences, status="stale")
        lines.append('Possibly stale: %s ("%s"): %s. Confirm or retire with %s %s.'
                     % (rec["id"], store._one_line(rec["what"], 80), sentences, retire.COMMAND, rec["id"]))
    return lines


def stale_claude_md(root, project):
    """The CLAUDE.md lines that point at something gone, one short line each. They are tidy's dead pointers: the
    edit to propose is in /never-say-it-twice:tidy, not here."""
    return ['Possibly stale: %s line %d ("%s"): %s.' % (rel, number, store._one_line(line, 100), "; ".join(sentences))
            for rel, number, line, sentences in stale.check_claude_md(root, project)]


def changes(root):
    """The lines about retired and possibly stale things, then tidy's, for the top of the printout."""
    lines, dead = retire_due(root), []
    try:
        project = stale.Project(root, seen_file=os.path.join(store.memory_dir(root), ".seen"))
        lines += check_stale(root, project)
        dead = stale_claude_md(root, project)
        project.save_seen()
    except Exception as err:  # the stale check is a nicety: never let it cost the memory printout
        sys.stderr.write("never-say-it-twice: stale check skipped (%s)\n" % err.__class__.__name__)
    if len(lines) > MAX_NOTICES:
        lines = lines[:MAX_NOTICES] + ["… and %d more; run %s to list the stale records."
                                       % (len(lines) - MAX_NOTICES, retire.COMMAND)]
    try:
        # duplicates, contradictions and these dead pointers: three short lines at most, then "N more"
        lines += tidy.session_start_lines(root, dead_pointers=dead)
    except Exception as err:
        sys.stderr.write("never-say-it-twice: tidy skipped (%s)\n" % err.__class__.__name__)
        lines += dead
    return lines


def in_claude_md_lines(root, records):
    """{record id: "line 3"} ("<file> line 3" for a file other than CLAUDE.md) for project-wide records that CLAUDE.md (or a .claude/rules file that holds
    everywhere) already states, the never-lines imported from there among them."""
    out = {}
    lines = [line for rel, text in written.files(root) for line in tidy.rule_lines(rel, text)]
    for rec in records:
        for line in lines:
            if tidy.relation(line.body, rec["what"]) == "duplicate":
                out[rec["id"]] = ("line %d" % line.number) if line.file == "CLAUDE.md" else written.where(line)
                break
    return out


QUIET = ("Mention these in one short line each only if the person's prompt is about CLAUDE.md or the project "
         "memory; otherwise do what was asked and say nothing about them.")


def build(root, notices=()):
    store.ensure_store(root)
    active = store.load_records(root, status="active")
    # A never-rule is the one thing Claude must know before it acts, whatever its scope: always shown here.
    never = [r for r in active if enforce.is_never_rule(r)]
    wide = [r for r in active if not enforce.is_never_rule(r) and not scopes.is_scoped(r)]
    scoped = len(active) - len(never) - len(wide)
    in_claude_md = in_claude_md_lines(root, never + wide)
    never = [r for r in never if r["id"] not in in_claude_md]
    wide = [r for r in wide if r["id"] not in in_claude_md]
    out = ["# Project memory (never-say-it-twice)", STORE_LINE, ""]
    if notices:
        out.append("Since the last session (%s Change CLAUDE.md only when the person accepts an edit that %s "
                   "shows):" % (QUIET, tidy.COMMAND))
        out.extend("- " + line for line in notices)
        out.append("")
    if not (never or wide):
        out.append("No project-wide records yet." if not (scoped or in_claude_md) else "No other project-wide records.")
    else:
        order = lambda r: (store.KINDS.index(r["kind"]), r["id"])
        shown_first = sorted(never, key=order) + sorted(wide, key=order)
        out.append("Project-wide records (they hold everywhere in this project; follow them):")
        shown = 0
        for rec in shown_first:
            block = hooklib.describe(rec)
            if rec in never:
                block.append("  enforced on: " + enforce.enforced_on_short(rec, root))
            if len(out) + len(block) > MAX_LINES - 2:
                break
            out.extend(block)
            shown += 1
        if shown < len(shown_first):
            out.append("- … %d more in .claude/memory/index.md: read it when one may matter"
                       % (len(shown_first) - shown))
    if in_claude_md:
        out.append("%s already in CLAUDE.md, so not repeated here (%s)." % (
            "1 record is" if len(in_claude_md) == 1 else "%d records are" % len(in_claude_md),
            ", ".join("%s: %s" % pair for pair in sorted(in_claude_md.items()))))
    if scoped:
        out.append("")
        out.append("%d more %s only to certain folders, tasks or commands; the plugin shows each one when it "
                   "applies." % (scoped, "record applies" if scoped == 1 else "records apply"))
    return "\n".join(out)


def main(hook_input):
    root = store.project_root(hook_input)
    if hook_input.get("source") in ("compact", "clear"):
        scopes.forget_delivered(root, hook_input.get("session_id"))  # the context lost what was shown
    store.ensure_store(root)
    try:
        moved = store.adopt_stray_stores(root)
    except Exception as err:  # moving old records is a repair: never let it cost the memory printout
        moved = []
        sys.stderr.write("never-say-it-twice: stray store check skipped (%s)\n" % err.__class__.__name__)
    try:
        store.fill_implied_tasks(root)  # records saved before never-rules had task words: once, logged
    except Exception as err:  # a nicety: never let it cost the memory printout
        sys.stderr.write("never-say-it-twice: task words skipped (%s)\n" % err.__class__.__name__)
    try:
        failures.settle(root)  # failures an earlier session left with no working form after them
    except Exception as err:  # learning is a nicety: never let it cost the memory printout
        sys.stderr.write("never-say-it-twice: failures skipped (%s)\n" % err.__class__.__name__)
    try:
        imported = written.sync(root)
    except Exception as err:  # enforcing CLAUDE.md lines is a nicety: never let it cost the memory printout
        imported = []
        sys.stderr.write("never-say-it-twice: CLAUDE.md never-lines skipped (%s)\n" % err.__class__.__name__)
    out = build(root, moved + imported + changes(root))
    start = store.start_folder(hook_input)
    if start != root:
        out = out.replace(STORE_LINE, STORE_LINE + " The project's top is %s (you were started in %s/): the store and "
                          "every path in a record are relative to the top." % (root, os.path.relpath(start, root)), 1)
    sys.stdout.write(out + "\n")


if __name__ == "__main__":
    hooklib.run(main)
