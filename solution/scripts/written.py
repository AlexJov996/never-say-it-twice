"""Never-rules the person wrote by hand in CLAUDE.md, .claude/CLAUDE.md or .claude/rules/*.md, enforced like any
never-rule record. Session start imports each one (sync) as a record, so a breach of it is counted and the second
one blocks.

    files(root)       [(relative name, [lines])] of the files the person writes rules in
    candidates(root)  the rule lines that forbid a command or a change to a path the plugin can match
    sync(root)        import the new lines, retire the records of lines changed or removed; notice lines

A line is imported when it forbids (tidy.polarity is "-") and names what to match: a command (enforce.implied_commands:
"Never run `npm install`") or a path in the project after an edit verb (enforce.implied_paths: "Don't edit anything
in `src/generated/`"). "Never commit .env" names neither, so it is left alone: under-matching is safe, over-blocking
is not. A rules file scoped to paths (frontmatter paths:) is left out too: its rule holds only there. So is a line
with a qualifier after the command or path ("Never run `git push` without asking me", "Never edit `src/generated/`
unless the schema changed"): it holds only sometimes, and the plugin cannot tell when. Session start says so once
per line (skipped_notices; the hashes of the lines it told about are kept in .claude/memory/.written-skipped).

The record's id is store.WRITTEN_PREFIX and a hash of the line as written, so a line is imported once, whatever
happens to its record later (superseded, unblocked, retired by hand). When the line is changed or removed, its
record is retired with that reason. A line a record already states (tidy.relation "duplicate") imports nothing.
The records keep applies empty: what they forbid is read from their what at each call, as for any never-rule saved
without applies, and session_start.in_claude_md_lines leaves them out of the printout, as CLAUDE.md already says them.
A line about the project's code (enforce.is_code_rule: "Never read `wiki/` with `fs` in a loader.") is imported as a
reminder only: it comes back on prompts that name its words and never counts a breach. No imported line ever denies
a Read (enforce.blocking).
"""
import hashlib
import os
import re
import time

import enforce
import store
import tidy

# What a rule about a path must say is done to it: "Don't edit src/generated/", "Never touch migrations/".
_EDIT_VERB = re.compile(r"\b(?:edit|edits|editing|hand-edit|change|changes|changing|modify|modifying|touch|touching|"
                        r"write|writing|overwrite|overwriting|delete|deleting|remove|removing|rename|renaming|move|"
                        r"moving|update|updating|create|creating|add|adding|alter|altering|read|reading|open|"
                        r"opening)\b", re.I)
_PATHS_KEY = re.compile(r"^\s*paths\s*:")
# Words after the command or path that make the rule hold only sometimes: "without asking me", "on prod",
# "unless the schema changed". In English, Serbian, German, Spanish and French. The fillers of enforce._FILLER_END
# ("in this repo", "here") are none.
_QUALIFIER_WORDS = (
    r"without|unless|until|outside|except|other\s+than|only|before|after|while|during|on\s+prod|on\s+production|"
    r"in\s+prod|in\s+production|in\s+ci|on\s+ci|in\s+staging|on\s+main|on\s+master|"
    r"bez|osim|samo|pre|posle|van|izvan|"
    r"ohne|au(?:ß|ss)er|nur|vor|nach|au(?:ß|ss)erhalb|"
    r"sin|salvo|excepto|s[óo]lo|antes|despu[ée]s|fuera|"
    r"sans|sauf|seulement|avant|apr[èe]s|hors")
_QUALIFIER = re.compile(r"(?<!\w)(?:%s)(?!\w)" % _QUALIFIER_WORDS, re.I)
_QUALIFIER_FIRST = re.compile(r"(?:%s)(?!\w)" % _QUALIFIER_WORDS, re.I)
_PATH_QUALIFIER = re.compile(r"(?<!\w)directly(?!\w)", re.I)  # "Don't edit src/generated/ directly": use codegen
_SENTENCE_END = re.compile(r"[.!?](?=\s|$)")
_SKIPPED_FILE = ".written-skipped"


def _rules_files(root):
    folder = store.rules_dir(root)
    out = []
    for top, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            if name.endswith(".md") and not name.startswith("."):
                out.append(os.path.relpath(os.path.join(top, name), root).replace(os.sep, "/"))
    return out


def _person_rules_file(root, rel):
    """[lines] of a .claude/rules file the person wrote and that holds everywhere, its frontmatter blanked (so line
    numbers stay right); None for a file this plugin wrote, one scoped to paths, or one that can't be read."""
    try:
        with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return None
    if "<!-- written by never-say-it-twice" in text:
        return None
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is not None:
            if any(_PATHS_KEY.match(l) for l in lines[1:end]):
                return None
            lines = [""] * (end + 1) + lines[end + 1:]
    return lines


def files(root):
    """[(relative name, [lines])]: CLAUDE.md, .claude/CLAUDE.md, then the person's .claude/rules/*.md files."""
    out = list(tidy.claude_md_files(root))
    for rel in _rules_files(root):
        lines = _person_rules_file(root, rel)
        if lines is not None:
            out.append((rel, lines))
    return out


def _probe(body):
    return {"what": body, "applies": {"paths": [], "tasks": [], "tools": []}}


def _names(body, root):
    """ "command" or "path" when the rule line body forbids a command or a change to a path in the project, else
    None."""
    probe = _probe(body)
    if enforce.implied_commands(probe):
        return "command"
    forbidden = enforce._forbidden_part(probe)
    if forbidden and _EDIT_VERB.search(forbidden[1]) and enforce.implied_paths(probe, root):
        return "path"
    return None


def _outside_spans(pattern, text):
    """The first match of pattern in text that is not inside a backticked span, or None."""
    spans = [m.span() for m in re.finditer(r"`[^`]*`", text)]
    return next((m for m in pattern.finditer(text) if not any(a < m.end() and m.start() < b for a, b in spans)),
                None)


def qualified(body, root, names=None):
    """True when the words after the command or path the line forbids (to the end of its sentence) hold a
    qualifier: "without asking me", "outside tmp/", "on prod", "unless the schema changed" ("directly" too, for a
    path). The clause the forbidden part ends at counts only through its first word ("unless", "while", ", except
    ..."); a reason after it ("because ... before") does not. A command written without backticks is left as it
    is: its words are its pattern."""
    names = names or _names(body, root)
    forbidden = enforce._forbidden_part(_probe(body))
    if not (names and forbidden):
        return False
    negation, part = forbidden
    rest = tidy.body_of(body)[negation.end():].strip()
    spans = list(re.finditer(r"`[^`]*`", part))
    if spans:
        start = spans[-1].end()
    elif names == "path":
        start = enforce.path_words(part, root)[-1][0].end()
    else:
        return False
    after = rest[start:]
    sentence_end = _outside_spans(_SENTENCE_END, after)
    if sentence_end:
        after = after[:sentence_end.start()]
    end = enforce._clause_end(after)
    head, tail = (after[:end.start()], after[end.start():]) if end else (after, "")
    tail = re.sub(r"^[\s,;:()\u2014-]+", "", tail)
    if _QUALIFIER.search(head) or _QUALIFIER_FIRST.match(tail):
        return True
    return names == "path" and bool(_PATH_QUALIFIER.search(head) or _PATH_QUALIFIER.match(tail))


def enforceable(body, root):
    """True when the rule line body forbids a command or a change to a path in the project, always: with no
    qualifier after it (qualified)."""
    names = _names(body, root)
    return bool(names) and not qualified(body, root, names)


def _sorted_lines(root):
    """([the never-lines to enforce], [the never-lines left out for a qualifier])."""
    take, skip = [], []
    for rel, lines in files(root):
        for line in tidy.rule_lines(rel, lines):
            if tidy.polarity(line.body) != "-":
                continue
            names = _names(line.body, root)
            if names:
                (skip if qualified(line.body, root, names) else take).append(line)
    return take, skip


def candidates(root):
    return _sorted_lines(root)[0]


def skipped(root):
    """The never-lines that name a command or path but hold only sometimes (qualified): not enforced."""
    return _sorted_lines(root)[1]


def _hash(text):
    return hashlib.sha1(text.strip().encode("utf-8")).hexdigest()[:12]


def record_id(text):
    return store.WRITTEN_PREFIX + _hash(text)


def _told(root):
    try:
        with open(os.path.join(store.memory_dir(root), _SKIPPED_FILE), encoding="utf-8") as f:
            return set(f.read().split())
    except OSError:
        return set()


def skipped_notices(root, lines, told_now=()):
    """One notice line for each qualified never-line not told about before; remembers them in .written-skipped.
    told_now: hashes already told about in another way (a record of the line retired for it)."""
    told = _told(root)
    new = [line for line in lines if _hash(line.text) not in told and _hash(line.text) not in told_now]
    hashes = told | set(told_now) | {_hash(line.text) for line in new}
    if hashes != told:
        store._write_text(os.path.join(store.memory_dir(root), _SKIPPED_FILE),
                          "".join(h + "\n" for h in sorted(hashes)))
    return ['%s "%s" is not enforced by the plugin: it holds only sometimes, and the plugin cannot tell when.'
            % (where(line), store._one_line(line.body, 100)) for line in new]


def where(line):
    return "%s line %d" % (line.file, line.number)


def _written_where(rec):
    """ "CLAUDE.md line 3" from an imported record's why."""
    m = re.match(r"^written in (.+)$", rec["why"])
    return m.group(1) if m else "its line"


def _when(root, line):
    """When the line was written: its commit time from git blame, else now."""
    seconds = tidy._line_time(root, line)
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds)) if seconds else store.now_utc()


def sync(root):
    """Import the never-lines not imported yet, keep each imported record's line number right, and retire the
    records whose line was changed or removed. Returns notice lines for session start."""
    store.ensure_store(root)
    lines, left_out = _sorted_lines(root)
    present = {}
    for line in lines:
        present.setdefault(record_id(line.text), line)
    qualified_ids = {record_id(line.text): line for line in left_out}
    notices, told_now = [], set()
    for rec in store.load_records(root, status="active"):
        if rec["id"].startswith(store.WRITTEN_PREFIX) and rec["id"] not in present:
            if rec["id"] in qualified_ids:  # imported by a version that took no notice of qualifiers
                line = qualified_ids[rec["id"]]
                reason = "%s holds only sometimes, and the plugin cannot tell when" % where(line)
                told_now.add(_hash(line.text))
            else:
                reason = "%s was changed or removed" % _written_where(rec)
            store.retire(root, rec["id"], reason)
            notices.append('Retired %s ("%s"): %s.' % (rec["id"], store._one_line(rec["what"], 80), reason))
    records = {r["id"]: r for r in store.load_records(root)}
    active = [r for r in records.values() if r["status"] == "active"]
    imported = []
    for rec_id, line in present.items():
        rec = records.get(rec_id)
        if rec is not None:  # imported before: once only
            if rec["status"] == "active" and rec["why"] != "written in " + where(line):
                store.update_field(root, rec_id, "why", "written in " + where(line))
            continue
        if any(tidy.relation(line.body, r["what"]) == "duplicate" for r in active):
            continue
        rec = store.new_record("rule", line.body, why="written in " + where(line), who="person",
                               said=line.text.strip(), when=_when(root, line), rec_id=rec_id)
        rec = store.import_record(root, rec, "from " + where(line))
        active.append(rec)
        imported.append(line)
    reminders = [l for l in imported if enforce.is_code_rule(_probe(l.body), root)]
    enforced = [l for l in imported if l not in reminders]
    if enforced:
        notices.append("Now enforced: %s (%s). The plugin counts each breach, and blocks from the second one."
                       % ("; ".join('%s "%s"' % (where(l), store._one_line(l.body, 60)) for l in enforced),
                          "never-lines written by hand"))
    if reminders:
        notices.append("Imported as a reminder: %s (a rule about code: it comes back on prompts that name its words, "
                       "and is never counted or blocked)."
                       % "; ".join('%s "%s"' % (where(l), store._one_line(l.body, 60)) for l in reminders))
    return notices + skipped_notices(root, left_out, told_now)
