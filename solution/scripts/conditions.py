"""Evaluate a record's `until` text: the condition under which the record stops holding.

    evaluate(until, root) -> Result(state, condition, detail)

state is MET (the condition is true now: retire the record), NOT_MET, or UNKNOWN (text this module can't read,
or it can't tell: no git, a branch that is nowhere to be found). Unknown is never treated as met.

Forms (case is ignored; a leading "until"/"when" and quotes or backticks around names are fine):

    never                                     (also empty, "always", "forever")
    after 2027-01-31                          (also 2027-01-31T09:00Z, 2027/01/31, 31 January 2027, Jan 31 2027)
    31.01.2027                                (day.month.year or day/month/year, a two- or four-digit year, alone
                                              or after do / до / posle / после / nakon / bis / nach / hasta /
                                              después de / jusqu'au / après le: all are "after 2027-01-31")
    branch redesign merged                    ("is merged", "has been merged", "merged into main")
    tag v2.0 exists                           ("is created", "is pushed")
    file src/legacy exists                    ("folder"/"dir" also fine; "the file ... exists")
    file src/legacy gone                      ("is gone", "is removed", "is deleted", "no longer exists", "is missing")
    package.json contains "vitest"            ("has", "includes")
    package.json lacks "jest"                 ("does not contain", "no longer contains")

normalize(until, now) is the condition as a record keeps it: any date form as "after YYYY-MM-DD", and "end of
January" as the last day of that month this year (next year once it is past), fixed when the record is saved; any
other text as written. Text no form reads (free text: "when the admin ships") is kept, and is never met: the record
holds until it is retired by hand.
"""
import calendar
import collections
import glob
import os
import re
import subprocess
import time

MET, NOT_MET, UNKNOWN = "met", "not met", "unknown"

Result = collections.namedtuple("Result", "state condition detail")

_LEAD = re.compile(r"^\s*(?:until|when|once)\s+", re.I)
_NAME = r"[`'\"]?(?P<{0}>[^\s`'\"]+)[`'\"]?"
_FILE_WORD = r"(?P<word>(?:the\s+)?(?:file|folder|directory|dir|path)\s+)"
_GONE = r"(?:is\s+|has\s+been\s+|was\s+|gets\s+)?(?:gone|removed|deleted|missing)|no\s+longer\s+exists|does\s*n[o']t\s+exist"
_EXISTS = r"(?:exists|is\s+there|is\s+created|is\s+added|appears)"

# A date as people write it in Serbian, German, Spanish and French: day.month.year or day/month/year.
_DMY = r"(?P<day>\d{1,2})(?P<sep>[./])(?P<month>\d{1,2})(?P=sep)(?P<year>\d{4}|\d{2})\.?"
# Words before such a date. "do", "до", "bis", "hasta", "jusqu'au": the rule holds until that date; "posle", "после",
# "nakon", "nach", "después de", "après le": it is stale after it. Both are the same condition, "after <date>".
_DATE_WORDS = (r"after|past|do|до|posle|после|nakon|након|bis(?:\s+(?:zum|einschlie(?:ß|ss)lich))?|"
               r"nach(?:\s+(?:dem|den))?|hasta(?:\s+el)?|despu[ée]s\s+(?:de(?:l|\s+el)?)|jusqu'(?:au|à|a)|"
               r"apr[èe]s(?:\s+le)?")
_FOREIGN_DATE = re.compile(r"^(?:(?:%s)\s+)?%s$" % (_DATE_WORDS, _DMY), re.I)
_MONTHS = ("january february march april may june july august september october november december").split()
_END_OF_MONTH = re.compile(r"^(?:the\s+)?end\s+of\s+(?P<month>%s)$" % "|".join(_MONTHS), re.I)

_FORMS = [
    ("never", re.compile(r"^(?:never|always|forever|-|none|n/a)?$", re.I)),
    ("after", _FOREIGN_DATE),
    ("after", re.compile(r"^(?:after|past)\s+(?P<date>.+)$", re.I)),
    ("branch", re.compile(r"^(?:the\s+)?branch\s+" + _NAME.format("name") +
                          r"\s+(?:is\s+|has\s+been\s+|was\s+|gets\s+)?merged(?:\s+(?:in)?to\s+" + _NAME.format("into") +
                          r")?$", re.I)),
    ("branch", re.compile(r"^(?:the\s+)?" + _NAME.format("name") + r"\s+branch\s+(?:is\s+|has\s+been\s+|was\s+|gets\s+)?merged"
                          r"(?:\s+(?:in)?to\s+" + _NAME.format("into") + r")?$", re.I)),
    ("tag", re.compile(r"^(?:the\s+)?tag\s+" + _NAME.format("name") + r"\s+(?:exists|is\s+created|is\s+pushed|is\s+there)$",
                       re.I)),
    ("gone", re.compile(r"^" + _FILE_WORD + "?" + _NAME.format("path") + r"\s+(?:" + _GONE + r")$", re.I)),
    ("exists", re.compile(r"^" + _FILE_WORD + "?" + _NAME.format("path") + r"\s+" + _EXISTS + r"$", re.I)),
    ("lacks", re.compile(r"^" + _FILE_WORD + "?" + _NAME.format("path") +
                         r"\s+(?:lacks|does\s*n[o']t\s+contain|no\s+longer\s+contains|is\s+missing)\s+(?P<text>.+)$", re.I)),
    ("contains", re.compile(r"^" + _FILE_WORD + "?" + _NAME.format("path") + r"\s+(?:contains|has|includes)\s+(?P<text>.+)$",
                            re.I)),
]

_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%B %d, %Y", "%b %d, %Y",
                 "%d.%m.%Y")
_DATETIME_FORMATS = ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%MZ", "%Y-%m-%dT%H:%M",
                     "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M")


def clean(until):
    """The condition as written, without a leading "until", surrounding space or a final full stop."""
    text = _LEAD.sub("", (until or "").strip())
    return " ".join(text.split()).rstrip(".")


def parse(until):
    """(form, fields) for a condition this module can read, or (None, {})."""
    text = clean(until)
    for form, regex in _FORMS:
        m = regex.match(text)
        if m:
            fields = {k: v for k, v in m.groupdict().items() if v is not None}
            if regex is _FOREIGN_DATE:
                iso = _dmy(fields)
                if iso is None:
                    continue
                fields = {"date": iso}
            if form == "gone" and "word" not in fields and not re.search(r"[/.]", fields["path"]):
                continue  # "the migration is gone" is about no file: without the word "file", a path needs a / or .
            fields.pop("word", None)
            if "text" in fields:
                fields["text"] = _unquote(fields["text"])
            return form, fields
    return None, {}


def _dmy(fields):
    """"YYYY-MM-DD" from the day, month and year of _DMY, or None for no such date. Day first; month first only when
    day first can't be a date ("12/31/2026")."""
    year = int(fields["year"])
    year += 2000 if len(fields["year"]) == 2 else 0
    for day, month in ((int(fields["day"]), int(fields["month"])), (int(fields["month"]), int(fields["day"]))):
        if 1 <= month <= 12 and 1 <= day <= calendar.monthrange(year, month)[1]:
            return "%04d-%02d-%02d" % (year, month, day)
        if fields["sep"] == ".":
            return None  # 12.31.2026 is no date anywhere
    return None


def normalize(until, now=None):
    """The condition as a record keeps it: "after YYYY-MM-DD" for every date form ("do 31.12.2026", "31/12/26",
    "end of January"), else until as written (stripped). "end of <month>" is the last day of that month in the year
    of now, or the next year when that day is past."""
    raw = " ".join((until or "").split())
    text = clean(until)
    m = _END_OF_MONTH.match(text)
    if m:
        today = time.gmtime(time.time() if now is None else now)
        month = _MONTHS.index(m.group("month").lower()) + 1
        year = today.tm_year
        if (month, calendar.monthrange(year, month)[1]) < (today.tm_mon, today.tm_mday):
            year += 1
        return "after %04d-%02d-%02d" % (year, month, calendar.monthrange(year, month)[1])
    form, fields = parse(until)
    if form == "after":
        when, has_time = parse_date(fields["date"])
        if when is not None and not has_time:
            return "after " + time.strftime("%Y-%m-%d", time.gmtime(when))
    return raw


def _unquote(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'`":
        return text[1:-1]
    return text


def evaluate(until, root, now=None):
    text = clean(until)
    form, f = parse(until)
    try:
        if form is None:
            return Result(UNKNOWN, text, "not a condition the plugin can check")
        if form == "never":
            return Result(NOT_MET, text or "never", "")
        if form == "after":
            return _after(text, f["date"], now)
        if form in ("branch", "tag"):
            return (_branch_merged if form == "branch" else _tag_exists)(root, text, f)
        path = _inside(root, f["path"])
        if path is None:
            return Result(UNKNOWN, text, "the path is outside the project")
        if form in ("exists", "gone"):
            there = _exists(path)
            return Result(MET if there == (form == "exists") else NOT_MET, text, "")
        return _contains(path, f["text"], form == "contains", text)
    except Exception as err:  # never let a strange condition break a hook
        return Result(UNKNOWN, text, "could not check it (%s)" % err.__class__.__name__)


# ---------------------------------------------------------------------------------------------------------------


def parse_date(text):
    """Seconds since the epoch (UTC) and whether the text held a time of day, or (None, False)."""
    text = text.strip().strip("\"'`")
    for fmt in _DATETIME_FORMATS:
        try:
            return calendar.timegm(time.strptime(text, fmt)), True
        except ValueError:
            pass
    for fmt in _DATE_FORMATS:
        try:
            return calendar.timegm(time.strptime(text, fmt)), False
        except ValueError:
            pass
    return None, False


def _after(text, date_text, now):
    when, has_time = parse_date(date_text)
    if when is None:
        return Result(UNKNOWN, text, "can't read the date %r" % date_text)
    if not has_time:
        when += 86400  # "after 31 January" holds all of 31 January
    now = time.time() if now is None else now
    return Result(MET if now >= when else NOT_MET, text, "")


def _inside(root, rel):
    rel = rel.strip().strip("\"'`")
    if not rel or rel.startswith("~") or "\x00" in rel:
        return None
    path = os.path.realpath(os.path.join(root, rel))
    real_root = os.path.realpath(root)
    if path != real_root and not path.startswith(real_root + os.sep):
        return None
    return path


def _exists(path):
    if any(c in path for c in "*?["):
        return bool(glob.glob(path))
    return os.path.lexists(path)


def _contains(path, needle, want, text):
    if not os.path.isfile(path):
        return Result(UNKNOWN, text, "%s is not there" % os.path.basename(path))
    with open(path, encoding="utf-8", errors="replace") as f:
        found = needle in f.read(4 * 1024 * 1024)
    return Result(MET if found == want else NOT_MET, text, "")


# ---------------------------------------------------------------------------------------------------------------
# git


def git(root, *args):
    """stdout of a git command run in root, or None when git is missing, it isn't a repository, or it failed."""
    try:
        proc = subprocess.run(("git",) + args, cwd=root, capture_output=True, text=True, timeout=5,
                              env=dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C"))
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def _ref_exists(root, ref):
    return git(root, "rev-parse", "--verify", "-q", ref + "^{commit}") is not None


def default_branch(root):
    """The branch work is merged into: origin's HEAD, then init.defaultBranch, main, master, trunk, develop."""
    head = git(root, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    names = []
    if head and head.strip():
        names.append(head.strip().split("/", 1)[-1])
    configured = git(root, "config", "--get", "init.defaultBranch")
    if configured and configured.strip():
        names.append(configured.strip())
    names += ["main", "master", "trunk", "develop"]
    for name in names:
        if _ref_exists(root, "refs/heads/" + name):
            return name
        if _ref_exists(root, "refs/remotes/origin/" + name):
            return "origin/" + name
    return None


def _branch_merged(root, text, f):
    name = f["name"]
    if git(root, "rev-parse", "--git-dir") is None:
        return Result(UNKNOWN, text, "not a git repository")
    into = f.get("into") or default_branch(root)
    if not into or not _ref_exists(root, into):
        return Result(UNKNOWN, text, "can't find the branch to merge into")
    if name == into.split("/", 1)[-1]:
        return Result(UNKNOWN, text, "%s is the branch it would be merged into" % name)
    merged = git(root, "branch", "-a", "--merged", into, "--format=%(refname:short)") or ""
    merged = {line.strip() for line in merged.splitlines()}
    local = _ref_exists(root, "refs/heads/" + name)
    remote = _ref_exists(root, "refs/remotes/origin/" + name)
    if local or remote:
        if name not in merged and "origin/" + name not in merged:
            return Result(NOT_MET, text, "")
        if local and _never_moved(root, name):
            return Result(NOT_MET, text, "the branch has no commits of its own yet")
        return Result(MET, text, "")
    # The branch was deleted, as is usual after a merge: look for its merge commit.
    subjects = git(root, "log", into, "--merges", "--format=%s", "-n", "2000") or ""
    pattern = re.compile(r"(?:Merge (?:remote-tracking )?branch '(?:origin/)?%s'|Merge pull request #\d+ from \S+/%s$)"
                         % (re.escape(name), re.escape(name)))
    if any(pattern.search(s) for s in subjects.splitlines()):
        return Result(MET, text, "")
    return Result(UNKNOWN, text, "there is no branch %s and no merge of it" % name)


def _never_moved(root, name):
    """True when the branch still points where it was created (git lists such a branch as merged, but nothing of
    it was ever merged)."""
    log = git(root, "reflog", "show", "--format=%gs", "refs/heads/" + name)
    if log is None:
        return False
    entries = [e for e in log.splitlines() if e.strip()]
    return len(entries) == 1 and entries[0].startswith("branch: Created from")


def _tag_exists(root, text, f):
    if git(root, "rev-parse", "--git-dir") is None:
        return Result(UNKNOWN, text, "not a git repository")
    found = git(root, "tag", "-l", f["name"])
    if found is None:
        return Result(UNKNOWN, text, "git tag failed")
    return Result(MET if found.strip() else NOT_MET, text, "")


# ---------------------------------------------------------------------------------------------------------------
# A condition that is already true when the record is written


_OPPOSITE = {"exists": "gone", "gone": "exists", "contains": "lacks", "lacks": "contains"}


def opposite(until):
    """For a file condition, the same condition turned around ("file x exists" -> "file x gone"); else None.
    Used when a record is saved with an until that is already true: "keep both until file src/legacy exists",
    written while src/legacy is there, can only mean "while it exists"."""
    form, f = parse(until)
    if form not in _OPPOSITE:
        return None
    path = f["path"]
    if form in ("exists", "gone"):
        return "file %s %s" % (path, _OPPOSITE[form])
    return '%s %s "%s"' % (path, _OPPOSITE[form], f["text"])


FORMS_HELP = ('never | after 2027-01-31 (or 31.01.2027, do 31.01.2027, end of January) | branch <name> merged | tag <name> exists | file <path> exists | '
              'file <path> gone | <file> contains "<text>" | <file> lacks "<text>"')
