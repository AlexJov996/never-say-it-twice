#!/usr/bin/env python3
"""Keep the instructions clean: find duplicates, contradictions, dead pointers and bloat in the project memory and
the project's CLAUDE.md, and propose exact edits. It never changes CLAUDE.md: the person accepts a proposal, then
Claude makes it.

    tidy.py                  the full report
    tidy.py --propose        (the new CLAUDE.md line on stdin) where that line should go: in place of the line it
                             contradicts or repeats, quoted exactly, or as a new line when nothing conflicts
    tidy.py --session-start  duplicates and contradictions in one short line each, at most three and then an
                             "N more" line, and the long lines in one line that counts them, only when the store
                             or CLAUDE.md changed since the last run (used by the SessionStart hook)

What it reports:
- records on one subject (duplicates), and records that contradict each other (one says do, the other don't, or
  they choose different tools: "use yarn" / "use pnpm");
- CLAUDE.md lines that contradict a record, repeat a scoped one (it is shown where it applies), or repeat or
  contradict each other;
- CLAUDE.md lines over 200 characters, and CLAUDE.md over 150 lines;
- pointers to files, scripts, make targets or commands that are gone, in CLAUDE.md and in records.
"""
import collections
import hashlib
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import conditions  # noqa: E402
import retire  # noqa: E402
import scopes  # noqa: E402
import stale  # noqa: E402
import store  # noqa: E402

MAX_LINE = 200
MAX_FILE_LINES = 150
SESSION_START_LINES = 3
COMMAND = "/never-say-it-twice:tidy"

Line = collections.namedtuple("Line", "file number text body")
# kind: duplicate | contradiction | long-line | dead-pointer | too-long. proposal: None or (file, number, old, new)
# where new is None to remove the line.
Finding = collections.namedtuple("Finding", "kind summary proposal")

_PREFIX = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?)")
# The verbs a rule puts before the command it forbids, in Serbian (Latin, Cyrillic), German, Spanish and French, as
# decisions.py reads those languages. Run verbs allow any program on PATH after them (enforce._command_in); use
# verbs only the known ones. German puts the infinitive last: "Nie git stash ausführen".
FOREIGN_RUN_VERBS = (
    r"pokre[ćc]i|pokreni|pokretati|pokrenuti|pokre[ćc]ite|pokrenite|izvr[šs]i|izvr[šs]avaj|izvr[šs]iti|pozivaj|pozovi|"
    r"pozivati|kucaj|ukucaj|kucati|покрећи|покрени|покретати|покренути|покрећите|покрените|изврши|извршавај|извршити|"
    r"позивај|позови|позивати|куцај|укуцај|куцати|"
    r"ausf(?:ü|ue)hren|aufrufen|starten|f(?:ü|ue)hre|rufe?|starte|"
    r"ejecutes|ejecutar|ejecuta|ejecuten|corras|correr|lances|lanzar|llames|llamar|invoques|invocar|escribas|"
    r"lancer|lance|lancez|ex[ée]cuter|ex[ée]cute|ex[ée]cutez|appeler|appelle|appelez|invoquer|taper|tape|tapez")
FOREIGN_USE_VERBS = (
    r"koristi|koristiti|koristite|koristimo|upotrebljavaj|upotrebljavati|користи|користити|користите|користимо|"
    r"употребљавај|употребљавати|"
    r"verwenden|verwende|verwendet|benutzen|benutze|benutzt|nutzen|nutze|nutzt|"
    r"uses|usar|usa|usen|utilices|utilizar|utiliza|"
    r"utiliser|utilise|utilisez|employer|emploie|employez")
# The verbs of a rule about files: touch, change, delete, write, add, commit. A word right after one of them is where
# the rule points (enforce.path_words), as after "under" or "in": "Не дирај wiki" is about wiki/.
FOREIGN_EDIT_VERBS = (
    r"dirati|diraj(?:te)?|menjati|menjaj(?:te)?|mijenjaj(?:te)?|brisati|bri[šs]i(?:te)?|pisati|pi[šs]i(?:te)?|"
    r"dodavati|dodaj(?:te)?|komitovati|komituj(?:te)?|"
    r"дирати|дирај(?:те)?|мењати|мењај(?:те)?|мијењај(?:те)?|брисати|бриши(?:те)?|писати|пиши(?:те)?|додавати|"
    r"додај(?:те)?|комитовати|комитуј(?:те)?|"
    r"anfassen|anfass|fasse?|(?:ä|ae)ndern|(?:ä|ae)ndere?|l(?:ö|oe)schen|l(?:ö|oe)sche?|bearbeiten|bearbeite|"
    r"ber(?:ü|ue)hren|ber(?:ü|ue)hre|"
    r"tocar|toques|toca|modificar|modifiques|modifica|borrar|borres|borra|editar|edites|"
    r"toucher|touche[sz]?|modifier|modifie[sz]?|supprimer|supprime[sz]?|[ée]diter|[ée]dite[sz]?")
# Words after a bare Serbian "ne" / "не" that make a statement, not an imperative: "Ne znam zašto build pada" (I
# don't know why the build fails), "Ne mogu", "Ne treba", "Ne radi" (it doesn't work) forbid nothing.
_NOT_IMPERATIVE = (
    r"znam|zna[šs]|znamo|znate|znaju|mogu|mo[žz]e[šs]?|mo[žz]emo|mo[žz]ete|treba|trebam|trebaju|[žz]elim|"
    r"[žz]eli[šs]?|[žz]elimo|vidim|vidi[šs]|vidimo|mislim|razumem|razumijem|radi|rade|valja|postoji|postoje|"
    r"bih|bi|bismo|biste|sećam|secam|verujem|vjerujem|"
    r"знам|знаш|знамо|знате|знају|могу|може[ш]?|можемо|можете|треба|требам|требају|желим|жели[ш]?|желимо|видим|"
    r"видиш|видимо|мислим|разумем|разумијем|ради|раде|ваља|постоји|постоје|бих|би|бисмо|бисте|сећам|верујем|вјерујем")
# German puts the verb first and the negation after it: "Führe nie pnpm db:push aus", "Fass wiki/families nicht an".
GERMAN_FIRST_VERBS = (r"f(?:ü|ue)hre|rufe?|starte|verwende|benutze|nutze|fasse?|(?:ä|ae)ndere?|l(?:ö|oe)sche?|"
                      r"bearbeite|ber(?:ü|ue)hre|schreibe?|committe|pushe?")
# The same negations in those languages. A bare Serbian "ne" / "не" negates before an imperative (any word but the
# statements of _NOT_IMPERATIVE), so "Не дирај wiki/" forbids and "Ne znam zašto build pada" does not. French comes
# first, so the "ne" of "Ne lance pas git stash" takes its "pas".
_FOREIGN_NEGATION = (
    r"ne\s+(?:jamais|pas|plus)|n'\S+\s+(?:jamais|pas|plus)|ne\s+\S+\s+(?:jamais|pas|plus)|jamais|"
    r"il\s+ne\s+faut\s+(?:jamais|pas)|on\s+ne\s+doit\s+(?:jamais|pas)|"
    r"nikad[a]?|nikako|nemoj(?:te)?|ne\s+sme(?:mo|š|s|te)?|ne(?=\s+(?:%(verbs)s)(?!\w))|"
    r"никад[а]?|никако|немој(?:те)?|не\s+сме(?:мо|ш|те)?|не(?=\s+(?:%(verbs)s)(?!\w))|zabranjeno|забрањено|"
    r"(?:ne|не)(?=\s+(?!(?:%(statements)s)(?![\w-]))[^\W\d_])|"
    r"(?:%(german)s)\s+(?:niemals|nie|kein(?:e|en|em|er|es)?)|"
    r"(?:%(german)s)(?=\s+[^,;]*?\s(?:nicht|nie|niemals)(?:\s+(?:an|aus|auf|mehr))?(?:[\s,;.!]|$))|"
    r"niemals|nie|kein(?:e|en|em|er|es)?|(?:du|wir|ihr|man)\s+(?:darfst|d(?:ü|ue)rfen|d(?:ü|ue)rft|darf|sollst|"
    r"sollen|sollt|solltest|sollte|m(?:ü|ue)sst)\s+(?:niemals|nie|nicht|kein\w*)|"
    r"nunca|jam[áa]s|prohibido"
) % {"verbs": FOREIGN_RUN_VERBS + "|" + FOREIGN_USE_VERBS, "statements": _NOT_IMPERATIVE,
     "german": GERMAN_FIRST_VERBS}
_FOREIGN_POLITE = r"bitte|por\s+favor|molim\s+(?:te|vas)|молим\s+(?:те|вас)|s'il\s+(?:te|vous)\s+pla[îi]t"
_NEGATIVE_START = re.compile(
    r"^(?:(?:always|please|we|you|should|must|and|but|also|so|then)\s+|(?:%s),?\s+)*(?:never|don'?t|do\s+not|avoid|"
    r"no|stop|must\s*n[o']t|should\s*n[o']t|shall\s+not|can'?t|cannot|not|%s)(?!\w)" % (_FOREIGN_POLITE,
                                                                                      _FOREIGN_NEGATION), re.I)
_NEGATIVE_ANYWHERE = re.compile(r"\b(?:is|are)\s+(?:not\s+allowed|forbidden|banned|not\s+ok(?:ay)?)\b"
                                r"|(?<!\w)(?:(?:ist|sind)\s+verboten|(?:est|sont)\s+interdite?s?|est[áa]\s+prohibido|"
                                r"(?:je|su)\s+zabranjen[oa]?|(?:је|су)\s+забрањен[оа]?)(?!\w)", re.I)


# ---------------------------------------------------------------------------------------------------------------
# Reading CLAUDE.md


def claude_md_files(root):
    """[(relative name, [lines])] for the project's CLAUDE.md files that exist."""
    out = []
    for rel in ("CLAUDE.md", os.path.join(".claude", "CLAUDE.md")):
        try:
            with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as f:
                out.append((rel, f.read().splitlines()))
        except OSError:
            pass
    return out


def body_of(text):
    """The words of a line without its list marker, emphasis and final full stop."""
    body = _PREFIX.sub("", text).strip()
    body = re.sub(r"[*_]{2}", "", body)
    return body.rstrip(" .")


# Words a full stop follows without ending the sentence: titles, Latin and common abbreviations, months, and the same
# in Serbian, German, Spanish and French. A single letter ("Krsta G.") and dotted letters ("e.g.", "U.S.") never
# end one either.
_ABBREVIATIONS = frozenset("""
    mr mrs ms dr prof st jr sr vs etc al approx incl excl no nr fig vol ch sec dept est inc ltd co corp ref resp
    jan feb mar apr jun jul aug sep sept oct nov dec mon tue wed thu fri sat sun
    npr tj itd itsl sl br str dipl ing gosp gđa gđica mr
    bzw usw ca evtl ggf vgl inkl nr hr fr
    sra srta pág ej aprox
    env mme mlle cf
""".split())
_OPENERS = "*_`\"'“‘«([¿¡"


def _ends_sentence(text, punct_start, next_start):
    """Whether the . ! ? at punct_start ends a sentence, the next one starting at next_start."""
    rest = text[next_start:].lstrip(_OPENERS)
    if not rest or not (rest[0].isupper() or text[next_start] == "`"):
        return False
    if text[punct_start] == ".":
        word = re.search(r"(\S*)$", text[:punct_start]).group(1).lstrip(_OPENERS)
        if len(word) == 1 and word.isalpha():
            return False  # an initial: Krsta G. Petrović
        if re.match(r"^(?:\w\.)+\w$", word):
            return False  # e.g. / U.S. / z.B.
        if word.lower() in _ABBREVIATIONS:
            return False
    before = text[:next_start]
    # Not inside a code span or bold / underline emphasis that is still open.
    return before.count("`") % 2 == 0 and before.count("**") % 2 == 0 and before.count("__") % 2 == 0


def split_line(line):
    """The line cut into its sentences, each with the line's list marker, the text of each exactly as written
    (emphasis, code, its own final punctuation). Cuts only where a sentence surely ends: after . ! ? (and any
    closing ** ` ) " ') and before a capital of any script; never after an initial or an abbreviation, never inside
    `code` or **bold**."""
    prefix = _PREFIX.match(line)
    prefix = prefix.group(1) if prefix else ""
    content = line[len(prefix):].strip()
    parts, start = [], 0
    for m in re.finditer(r"[.!?]+[*_`)\]\"'”’»]*(\s+)", content):
        if _ends_sentence(content, m.start(), m.end()):
            parts.append(content[start:m.start(1)])
            start = m.end()
    parts.append(content[start:])
    return [prefix + p for p in parts if p.strip()]


_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?$")


def is_row(text):
    """A markdown table row: | Package manager | pnpm |."""
    stripped = (text or "").strip()
    return stripped.startswith("|") and stripped.count("|") >= 2 and not _TABLE_SEPARATOR.match(stripped)


def row_body(text):
    """A table row said as a statement: "Package manager: pnpm" from | Package manager | pnpm |."""
    cells = [c.strip() for c in re.split(r"(?<!\\)\|", text.strip().strip("|"))]
    cells = [c for c in cells if c]
    if not cells:
        return ""
    return body_of(cells[0] + (": " + ", ".join(cells[1:]) if len(cells) > 1 else ""))


def _first_cell(text):
    return row_body(text).split(":", 1)[0].strip().lower()


def comparable(lines, a, b):
    """Whether two rule lines of one file (Line tuples, lines the file's text) can repeat or contradict each other.
    Rows of one table list things side by side ("npm | dropped", "pnpm | in use"), so they are only compared when
    they are about the same thing, their first cell ("Package manager | pnpm" and "Package manager | bun")."""
    if not (is_row(a.text) and is_row(b.text)):
        return True
    low, high = sorted((a.number, b.number))
    if not all(n - 1 < len(lines) and lines[n - 1].strip().startswith("|") for n in range(low, high + 1)):
        return True
    return _first_cell(a.text) == _first_cell(b.text)


def rule_lines(rel, lines):
    """The lines of a markdown file that can state a rule: prose lines and table data rows (said as "first cell:
    other cells"), not headings, code, comments, table headers and separators, or blanks."""
    out, in_fence, in_comment = [], False, False
    for number, text in enumerate(lines, 1):
        stripped = text.strip()
        if re.match(r"^(```|~~~)", stripped):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if in_comment or stripped.startswith("<!--"):
            in_comment = "-->" not in stripped
            continue
        if stripped.startswith("|"):
            header = number < len(lines) and _TABLE_SEPARATOR.match(lines[number].strip())
            body = row_body(text) if is_row(text) and not header else ""
            if len(body.split()) >= 2:
                out.append(Line(rel, number, text, body))
            continue
        if not stripped or stripped.startswith(("#", ">", "<")) or re.match(r"^[-=*_]{3,}$", stripped):
            continue
        body = body_of(text)
        if len(body.split()) >= 2:
            out.append(Line(rel, number, text, body))
    return out


# ---------------------------------------------------------------------------------------------------------------
# Two statements about the same thing


def polarity(text):
    """"-" for a statement that forbids ("Never force-push", "Don't use npm", "X is not allowed"), else "+"."""
    body = body_of(text)
    return "-" if _NEGATIVE_START.match(body) or _NEGATIVE_ANYWHERE.search(body) else "+"


def _norm(text):
    return " ".join(re.findall(r"[a-z0-9_]+", store.nfc(body_of(text)).lower()))


# "or" / "and" in English, Serbian (Latin, Cyrillic), German, Spanish and French.
_JOINERS = frozenset("or and nor ili i или и oder und o y u e ou et".split())


def choices(text):
    """store.choices, with the members of a group that make up the forbidden part of a never-statement rejected
    (enforce._forbidden_part): "Don't use npm or yarn, use pnpm" rejects yarn too, and chooses pnpm; "Nie npm
    verwenden" rejects npm. Only when the forbidden part is those members alone, joined by or / and: a command
    ("Never run `pnpm db:push`") or a path rejects nothing."""
    import enforce  # enforce imports tidy
    out = store.choices(text)
    forbidden = enforce._forbidden_part({"what": text, "applies": {"paths": [], "tasks": [], "tools": []}})
    if not forbidden:
        return out
    part = forbidden[1].strip()
    part = part[enforce._LEAD_VERB.match(part).end():]
    trailing = enforce._TRAILING_VERB.search(part)
    if trailing:
        part = part[:trailing.start()]
    tokens = [t for sentence in store._sentences(part) for t in sentence]
    for index, (group, _) in enumerate(store.ALTERNATIVES):
        # The members the forbidden part starts with, joined by or / and ("npm or yarn in this repo"), and not
        # the head of a command ("pnpm db:push", "pnpm test").
        named, last = set(), None
        for i, token in enumerate(tokens):
            if token.word in group:
                named.add(token.word)
                last = i
            elif token.word not in _JOINERS:
                break
        if named and not store._heads_command(tokens, last):
            chosen, rejected = out.get(index, (set(), set()))
            out[index] = (chosen - named, rejected | named)
    return out



def _picks(found):
    """True when a statement names two members of one group: one it chooses and one it rejects ("Don't use npm,
    we use pnpm"). Its choice, not its polarity, is what it says."""
    return any(chosen and rejected for chosen, rejected in found.values())


def relation(a, b):
    """"duplicate" when two statements say the same thing, "contradiction" when they are about the same thing
    and disagree (do / don't, or different choices among alternatives), else None. A statement that names two
    members of one group of alternatives is compared by the member it chooses, not by do / don't: "Don't use
    npm, we use pnpm." says what "We use pnpm now" says."""
    if _norm(a) == _norm(b):
        return "duplicate"
    choice = store.choice_relation(a, b, choices)
    if choice == "conflict":
        return "contradiction"
    words_a, words_b = store.topic_words(body_of(a)), store.topic_words(body_of(b))
    shared = words_a & words_b
    smaller = min(len(words_a), len(words_b))
    if not smaller:
        return None
    ratio = len(shared) / float(smaller)
    covers_larger = len(shared) / float(max(len(words_a), len(words_b))) >= 0.4
    if choice == "same" and ratio >= 0.5 or len(shared) >= 2 and ratio >= 0.75 and covers_larger:
        # do / don't on the same thing; "don't snapshot components" and "snapshots are fine for API payloads"
        # share too little to clash. A short line that names a few things a long paragraph also names says less
        # than the paragraph: it repeats it only when the shared words are a fair part of both.
        if choice == "same" and (_picks(choices(a)) or _picks(choices(b))):
            return "duplicate"
        return "contradiction" if polarity(a) != polarity(b) else "duplicate"
    return None


def _swap(line, a, b):
    """line with the words a and b swapped, keeping each word's capitals."""
    def fit(word, like):
        return word.upper() if like.isupper() and len(like) > 1 else (word.capitalize() if like[:1].isupper() else word)
    return re.sub(r"\b(%s|%s)\b" % (re.escape(a), re.escape(b)),
                  lambda m: fit(b if m.group(1).lower() == a else a, m.group(1)), line, flags=re.I)


def replacement(old_line, new_text):
    """The line to put in place of old_line so that it says what new_text says. A different choice among
    alternatives is a one-word swap ("- Use yarn to install" -> "- Use pnpm to install"); otherwise the new text
    takes the old line's list marker and full stop. A table row is only ever replaced by a row: the swapped one,
    or new_text when that is a row itself; else None (the person edits the row)."""
    if is_row(old_line) and is_row(new_text):
        return new_text.strip()
    if is_row(new_text):
        new_text = row_body(new_text)
    old_choices, new_choices = choices(old_line), choices(new_text)
    for index in set(old_choices) & set(new_choices):
        old_chosen, new_chosen = old_choices[index][0], new_choices[index][0]
        if len(old_chosen) == 1 and len(new_chosen) == 1 and old_chosen != new_chosen:
            swapped = _swap(old_line, next(iter(old_chosen)), next(iter(new_chosen)))
            if (store.choice_relation(swapped, new_text, choices) != "conflict"
                    and polarity(swapped) == polarity(new_text)):
                return swapped
    if is_row(old_line):
        return None
    prefix = _PREFIX.match(old_line)
    text = new_text.strip().rstrip(".")
    return (prefix.group(1) if prefix else "") + text + ("." if old_line.rstrip().endswith(".") else "")


def _line_time(root, line):
    """When the line was last changed, from git blame (seconds), or None."""
    out = conditions.git(root, "blame", "--porcelain", "-L", "%d,%d" % (line.number, line.number), "--", line.file)
    m = re.search(r"^committer-time (\d+)$", out or "", re.M)
    return int(m.group(1)) if m else None


def _quote(text, limit=90):
    return '"%s"' % store._one_line(text, limit)


# ---------------------------------------------------------------------------------------------------------------
# Findings


def record_findings(records):
    """Active records on one subject, or that contradict each other."""
    out, seen = [], set()
    by_time = sorted(records, key=lambda r: (r["source"]["when"], r["id"]))
    for i, a in enumerate(by_time):
        for b in by_time[i + 1:]:
            same = store.same_subject_score(a, b) > 0
            rel = relation(a["what"], b["what"])
            scopes_apart = (a["applies"]["paths"] and b["applies"]["paths"]
                            and not set(map(store.normalise_path, a["applies"]["paths"]))
                            & set(map(store.normalise_path, b["applies"]["paths"])))
            if (a["id"], b["id"]) in seen or not (same or rel) or scopes_apart:
                continue
            seen.add((a["id"], b["id"]))
            kind = "contradiction" if rel == "contradiction" else "duplicate"
            out.append(Finding(kind, "%s records %s %s and %s %s (newer): keep the newer, retire the other with "
                                     "/never-say-it-twice:retire %s." % (
                                         "Contradicting" if kind == "contradiction" else "Duplicate", a["id"],
                                         _quote(a["what"], 60), b["id"], _quote(b["what"], 60), a["id"]), None))
    return out


def claude_md_findings(root, records, files):
    out = []
    lines = [line for rel, text in files for line in rule_lines(rel, text)]
    taken = set()
    for line in lines:
        for rec in records:
            rel = relation(line.body, rec["what"])
            if not rel:
                continue
            taken.add((line.file, line.number))
            if rel == "contradiction":
                new = replacement(line.text, rec["what"])
                out.append(Finding("contradiction", "%s line %d contradicts record %s %s (%s, %s)%s." % (
                    line.file, line.number, rec["id"], _quote(rec["what"], 60), rec["source"]["who"],
                    rec["source"]["when"][:10], "" if new else ": change the row %s to say so" % _quote(line.text)),
                    (line.file, line.number, line.text, new) if new else None))
            elif scopes.is_scoped(rec):
                # a rule for some folders or commands, stated for the whole project: the record already brings
                # it back where it applies
                out.append(Finding("duplicate", "%s line %d repeats record %s %s, which applies only to %s and is "
                                                "shown there." % (line.file, line.number, rec["id"],
                                                                  _quote(rec["what"], 60), store.scope_words(rec)),
                                   (line.file, line.number, line.text, None)))
            # A project-wide record that CLAUDE.md also states is fine: the line is what the person reads, the
            # record keeps the why, and the session start doesn't print it twice.
            break
    for i, a in enumerate(lines):
        for b in lines[i + 1:]:
            if (b.file, b.number) in taken or (a.file, a.number) in taken:
                continue
            if a.file == b.file and not comparable(dict(files)[a.file], a, b):
                continue
            rel = relation(a.body, b.body)
            if rel == "duplicate":
                taken.add((b.file, b.number))
                out.append(Finding("duplicate", "%s line %d repeats line %d." % (b.file, b.number, a.number)
                                   if a.file == b.file else "%s line %d repeats %s line %d."
                                   % (b.file, b.number, a.file, a.number), (b.file, b.number, b.text, None)))
            elif rel == "contradiction":
                time_a, time_b = _line_time(root, a), _line_time(root, b)
                older = a if time_a is not None and time_b is not None and time_a < time_b else (
                    b if time_a is not None and time_b is not None and time_b < time_a else None)
                summary = "%s line %d contradicts %s line %d" % (a.file, a.number, b.file, b.number)
                if older is None:
                    out.append(Finding("contradiction", summary + ": ask the person which one holds, then remove "
                                                                  "the other.", None))
                else:
                    taken.add((older.file, older.number))
                    out.append(Finding("contradiction", summary + "; line %d is the older one." % older.number,
                                       (older.file, older.number, older.text, None)))
    for rel_file, text in files:
        for number, line in enumerate(text, 1):
            if len(line) > MAX_LINE and (rel_file, number) not in taken and not line.lstrip().startswith(("|", "```")):
                parts = split_line(line)
                new = None
                if len(parts) > 1 and all(len(p) <= MAX_LINE for p in parts):
                    new = "\n".join(parts)
                out.append(Finding("long-line", "%s line %d is %d characters (over %d): %s." % (
                    rel_file, number, len(line), MAX_LINE, "split it" if new else "shorten it"),
                    (rel_file, number, line, new) if new else None))
        if len(text) > MAX_FILE_LINES:
            removable = sum(1 for f in out if f.proposal and f.proposal[0] == rel_file and f.proposal[3] is None)
            out.append(Finding("too-long", "%s is %d lines (over %d)%s; move rules that hold only for some folders "
                                           "or commands into records with /never-say-it-twice:remember." % (
                                               rel_file, len(text), MAX_FILE_LINES,
                                               (": the proposals here remove %d" % removable) if removable else ""),
                               None))
    return out


def dead_pointer_proposal(root, rel_file, number, line, gone, project):
    """(file, number, old, new) for a CLAUDE.md line whose pointers are gone: each renamed thing put right
    (from git), or the line removed when something is gone with no rename to point at."""
    new = line
    for ref, _ in gone:
        target = stale.renamed_to(ref, project)
        if target is None:
            return (rel_file, number, line, None)
        if ref.kind == "path":
            new = re.sub(r"(?<![\w/.-])%s(?![\w-])" % re.escape(ref.value), target, new)
        else:
            shown = ref.shown.replace(ref.value, target)
            new = new.replace(ref.shown, shown) if ref.shown in new else re.sub(
                r"\b%s\b" % re.escape(ref.value), target, new)
    return (rel_file, number, line, new if new != line else None)


def dead_pointer_findings(root, records, project):
    out = []
    for rel_file, number, shown, sentences in stale.check_claude_md(root, project):
        original = _original_line(root, rel_file, number)
        refs = stale.references(original if original is not None else shown, root)
        gone = stale.missing(refs, project)
        proposal = dead_pointer_proposal(root, rel_file, number, original, gone, project) if original else None
        out.append(Finding("dead-pointer", "%s line %d points at what is gone: %s." % (
            rel_file, number, "; ".join(sentences)), proposal))
    for rec in records:
        gone = retire.missing_for(root, rec, project)
        if gone:
            out.append(Finding("dead-pointer", "Record %s %s points at what is gone: %s. Retire it with "
                                               "/never-say-it-twice:retire %s, or keep it with ... %s keep." % (
                                                   rec["id"], _quote(rec["what"], 60),
                                                   "; ".join(s for _, s in gone), rec["id"], rec["id"]), None))
    for rec in store.load_records(root, status="stale"):
        out.append(Finding("dead-pointer", "Record %s %s is marked possibly stale: retire it with "
                                           "/never-say-it-twice:retire %s, or keep it with ... %s keep."
                           % (rec["id"], _quote(rec["what"], 60), rec["id"], rec["id"]), None))
    return out


def _original_line(root, rel_file, number):
    for rel, lines in claude_md_files(root):
        if rel == rel_file and 0 < number <= len(lines):
            return lines[number - 1]
    return None


def findings(root, dead_pointers=True):
    records = store.load_records(root, status="active")
    files = claude_md_files(root)
    out = record_findings(records) + claude_md_findings(root, records, files)
    if dead_pointers:
        project = stale.Project(root, seen_file=os.path.join(store.memory_dir(root), ".seen"))
        out += dead_pointer_findings(root, records, project)
    return out


# ---------------------------------------------------------------------------------------------------------------
# Output


def render_proposal(proposal, indent="   "):
    rel_file, number, old, new = proposal
    lines = ["%s%s line %d" % (indent, rel_file, number), "%sold: %s" % (indent, old)]
    if new is None:
        lines.append("%snew: remove" % indent)
    else:
        lines.extend("%snew: %s" % (indent, part) for part in new.split("\n"))
    return lines


def report(root):
    found = findings(root)
    if not found:
        return "Nothing to tidy: no duplicates, contradictions, long lines or dead pointers."
    out = ["%d finding%s. Proposed CLAUDE.md edits are not applied: show them to the person and make only the ones "
           "they accept." % (len(found), "" if len(found) == 1 else "s"), ""]
    for i, finding in enumerate(found, 1):
        out.append("%d. %s" % (i, finding.summary))
        if finding.proposal:
            out.extend(render_proposal(finding.proposal))
    return "\n".join(out)


def session_start_lines(root, limit=SESSION_START_LINES, dead_pointers=()):
    """What session start says about tidying. Duplicates and contradictions (only when the store or CLAUDE.md
    changed since the last run) and dead_pointers (the stale check's CLAUDE.md lines, every session start) are one
    short line each, without the edit to propose (that stays in tidy), except that a contradiction ends with the
    line it would become (short_replacement): limit lines at most, then one "N more" line. Long lines and an
    over-long file are one line in total that only counts them: never a list."""
    found = changed_findings(root)
    lines = ["Tidy: " + (f.summary.rstrip(".") + short_replacement(f) if short_replacement(f) else f.summary)
             for f in found if f.kind in ("duplicate", "contradiction")]
    lines += list(dead_pointers)
    if len(lines) > limit:
        lines = lines[:limit] + ["Tidy: %d more; run %s for all of them." % (len(lines) - limit, COMMAND)]
    size = size_line(found)
    return lines + ([size] if size else [])


SHORT_REPLACEMENT = 160


def short_replacement(finding):
    """' → "<new line>"' after a contradiction whose edit replaces one line with one short line, else "". Without
    it, Claude words the replacement itself, and the words drift from what the record says."""
    if finding.kind != "contradiction" or not finding.proposal:
        return ""
    new = finding.proposal[3]
    if not new or "\n" in new or len(new.strip()) > SHORT_REPLACEMENT:
        return ""
    return ' → "%s"' % new.strip()


def changed_findings(root):
    """tidy's findings without dead pointers (the stale check has those), when the store or CLAUDE.md changed since
    the last call; else []."""
    mark = os.path.join(store.memory_dir(root), ".tidy")
    stamp = fingerprint(root)
    try:
        with open(mark, encoding="utf-8") as f:
            if f.read().strip() == stamp:
                return []
    except OSError:
        pass
    found = findings(root, dead_pointers=False)
    try:
        with open(mark, "w", encoding="utf-8") as f:
            f.write(stamp + "\n")
    except OSError:
        pass
    return found


def size_line(found):
    """One line that counts the long lines and says when a file is over-long, per file, or ""."""
    long_lines, too_long = collections.OrderedDict(), {}
    for f in found:
        if f.kind == "long-line":
            rel_file = f.summary.split(" line ", 1)[0]
            long_lines[rel_file] = long_lines.get(rel_file, 0) + 1
        elif f.kind == "too-long":
            match = re.match(r"^(.*) is (\d+) lines \(over", f.summary)
            if match:
                too_long[match.group(1)] = int(match.group(2))
                long_lines.setdefault(match.group(1), 0)
    parts = []
    for rel_file, count in long_lines.items():
        said = []
        if count:
            said.append("has %d line%s over %d characters" % (count, "" if count == 1 else "s", MAX_LINE))
        if rel_file in too_long:
            said.append("is %d lines long (over %d)" % (too_long[rel_file], MAX_FILE_LINES))
        parts.append("%s %s" % (rel_file, " and ".join(said)))
    if not parts:
        return ""
    return "Tidy: %s; run %s to see them." % (", ".join(parts), COMMAND)


def fingerprint(root):
    """Changes when a record or CLAUDE.md changes."""
    digest = hashlib.sha1()
    folder = store.records_dir(root)
    names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    paths = [os.path.join(folder, n) for n in names] + [os.path.join(root, rel) for rel in
                                                         ("CLAUDE.md", os.path.join(".claude", "CLAUDE.md"))]
    for path in paths:
        try:
            st = os.stat(path)
        except OSError:
            continue
        digest.update(("%s %d %d\n" % (path, st.st_size, st.st_mtime_ns)).encode())
    return digest.hexdigest()


def propose(root, new_line):
    """Where a new CLAUDE.md line goes: in place of the line it contradicts or repeats, else as a new line."""
    new_line = new_line.strip()
    if not new_line:
        return "Give the new line on stdin."
    files = claude_md_files(root) or [("CLAUDE.md", [])]
    for rel, lines in files:
        for line in rule_lines(rel, lines):
            rel_kind = relation(line.body, new_line)
            if rel_kind == "duplicate":
                return "\n".join(["%s line %d already says this: no change needed." % (rel, line.number),
                                  "   old: %s" % line.text])
            if rel_kind == "contradiction":
                new = new_line if _PREFIX.match(new_line) and not is_row(line.text) else replacement(line.text,
                                                                                                    new_line)
                if new is None:
                    return "\n".join(["%s line %d is a table row that says otherwise: change that row to say it, "
                                      "do not add a second line:" % (rel, line.number), "   old: %s" % line.text])
                return "\n".join(["Replace the line it contradicts; do not add a second one:"]
                                 + render_proposal((rel, line.number, line.text, new)))
    rel, lines = files[0]
    after = len(lines)
    while after and not lines[after - 1].strip():
        after -= 1
    return "\n".join(["Nothing in %s says otherwise: add it as a new line after line %d:" % (rel, after),
                      "   new: %s" % new_line])


def main(argv):
    root = store.project_root()
    if argv[:1] == ["--propose"]:
        text = " ".join(argv[1:]) or sys.stdin.read()
        print(propose(root, text))
    elif argv[:1] == ["--session-start"]:
        print("\n".join(session_start_lines(root)))
    else:
        print(report(root))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
