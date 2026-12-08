"""The project memory store, kept inside the project the plugin is used on (never inside the plugin):

    <project>/.claude/memory/
        index.md          one line per active record: id, kind, where it applies, what
        records/<id>.md   one file per record: YAML frontmatter (the data) and a short readable body
        log.md            append-only history: added, retired, superseded, blocked, ...

Every byte this module writes goes through scrub() (see _write_text and _append_text), so no secret reaches disk.

Records are YAML frontmatter that a small reader here can parse without PyYAML: strings are written in JSON double
quotes (also valid YAML), lists as ["a", "b"], and two nested mappings, source and applies. The reader also accepts
plain scalars, single quotes and block lists, so a record edited by hand still loads.

Python 3.9+, standard library only.
"""
import collections
import copy
import fcntl
import hashlib
import json
import os
import re
import tempfile
import time
import unicodedata
from contextlib import contextmanager

from scrub import REMOVED, env_secrets, scrub

KINDS = ("decision", "rule", "fact", "failure", "preference")
STATUSES = ("active", "retired", "superseded", "stale")
WHO = ("person", "claude", "tool-output")
ENFORCE = ("remind", "block")
_ID_PREFIX = {"decision": "dec", "rule": "rule", "fact": "fact", "failure": "fail", "preference": "pref"}
# The ids of rules imported from a never-line the person wrote in CLAUDE.md or .claude/rules/ (written.py): this
# prefix and a hash of the line.
WRITTEN_PREFIX = "rule-md-"

# Every field of a record, in the order it is written. Dotted names are nested under source: and applies:.
FIELDS = (
    ("id", str), ("kind", str), ("what", str), ("why", str),
    ("source.who", str), ("source.by", str), ("source.when", str), ("source.session", str), ("source.said", str),
    ("applies.paths", list), ("applies.tasks", list), ("applies.tools", list),
    ("until", str), ("status", str), ("superseded_by", str), ("breaches", int), ("enforce", str),
)
_FIELD_TYPES = dict(FIELDS)

_ID_RE = re.compile(r"^[a-z][a-z0-9-]{2,63}$")
_WHEN_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_EVENT_RE = re.compile(r"^[a-z][a-z-]{1,30}$")
_PLAIN_RE = re.compile(r"^[a-z][a-z0-9-]*$")
_YAML_WORDS = {"true", "false", "yes", "no", "on", "off", "null", "y", "n"}

INDEX_HEADER = (
    "# Project memory\n\n"
    "Active records kept by the never-say-it-twice plugin, one per line: id · kind · where it applies · what · who "
    "said it.\n"
    "This file is rebuilt from records/: change a record, not this file.\n\n"
)
LOG_HEADER = (
    "# Memory log\n\n"
    "Append-only history of the records in records/: when each was added, retired, superseded or blocked "
    "something.\n\n"
)


# ---------------------------------------------------------------------------------------------------------------
# Paths


def start_folder(hook_input=None):
    """Where Claude was started: CLAUDE_PROJECT_DIR, else the hook input's cwd, else the current folder."""
    start = os.environ.get("CLAUDE_PROJECT_DIR")
    if not start and isinstance(hook_input, dict):
        start = hook_input.get("cwd")
    return os.path.abspath(start or os.getcwd())


def project_root(hook_input=None):
    """The project the plugin runs in, the same whichever folder of it Claude was started in (find_root of
    start_folder), so a session started in a subfolder and one started at the top share one store."""
    return find_root(start_folder(hook_input))


_PROJECT_MARKERS = (".git", ".claude", "CLAUDE.md")


def find_root(start):
    """The folder Claude was started in, when it is plainly a project: it holds .git (a folder or, in a worktree
    or submodule, a file), .claude/ or CLAUDE.md (and so .claude/memory/ too). A project with no .git that sits
    inside another checkout, like a scenario folder, keeps its own store. A start folder with none of those is a
    subfolder: it walks up to the nearest folder with .git, the top of its repository, else stays where it is.
    The home folder and / are never taken from below: a dotfiles repository in ~ would make ~/.claude, Claude
    Code's own folder, the store of every project under it."""
    start = os.path.abspath(start)
    if any(os.path.exists(os.path.join(start, m)) for m in _PROJECT_MARKERS):
        return start
    home = os.path.realpath(os.path.expanduser("~"))
    folder = os.path.dirname(start)
    while folder != os.path.dirname(folder) and os.path.realpath(folder) != home:
        if os.path.exists(os.path.join(folder, ".git")):
            return folder
        folder = os.path.dirname(folder)
    return start


def memory_dir(root):
    return os.path.join(root, ".claude", "memory")


def records_dir(root):
    return os.path.join(memory_dir(root), "records")


def record_path(root, rec_id):
    _check_id(rec_id)
    return os.path.join(records_dir(root), rec_id + ".md")


def now_utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ---------------------------------------------------------------------------------------------------------------
# The only two ways this module writes to disk. Both scrub.


def _project_of(path):
    """The project folder a store path belongs to (the folder holding .claude/), or None."""
    parts = os.path.abspath(path).split(os.sep)
    if ".claude" in parts:
        return os.sep.join(parts[:len(parts) - 1 - parts[::-1].index(".claude")]) or os.sep
    return os.path.dirname(os.path.abspath(path))  # CLAUDE.md sits in the project folder itself


def _scrub_for(path, text):
    return scrub(text, env_secrets(_project_of(path)))


def _write_text(path, text):
    """Write text to path atomically, after scrubbing it (also of the values in the project's .env files)."""
    text = _scrub_for(path, text)
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-", suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _append_text(path, text):
    """Append text to path, after scrubbing it. One write call, so short lines from parallel hooks don't interleave."""
    text = _scrub_for(path, text)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(text)


@contextmanager
def _locked(root):
    """Hold an exclusive lock on the store while a read-modify-write runs (hooks can run in parallel)."""
    os.makedirs(memory_dir(root), exist_ok=True)
    with open(os.path.join(memory_dir(root), ".lock"), "a") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


# ---------------------------------------------------------------------------------------------------------------
# Creating the store


GITIGNORE = (
    "# never-say-it-twice: per-session and lock files, not project memory\n"
    ".delivered/\n"
    ".pending/\n"
    ".capture/\n"
    ".prompts/\n"
    ".seen\n"
    ".tidy\n"
    ".written-skipped\n"
    ".lock\n"
    ".tmp-*\n"
)
RULE_MARKER = "<!-- written by never-say-it-twice from .claude/memory/records/%s.md: change the record, not this file -->"


def rules_dir(root):
    return os.path.join(root, ".claude", "rules")


def ensure_gitignore(root):
    """Write .claude/memory/.gitignore, or add the lines an older version of it lacks."""
    path = os.path.join(memory_dir(root), ".gitignore")
    if not os.path.exists(path):
        _write_text(path, GITIGNORE)
        return
    with open(path, encoding="utf-8") as f:
        current = f.read()
    missing = [l for l in GITIGNORE.splitlines() if l and not l.startswith("#") and l not in current.splitlines()]
    if missing:
        _append_text(path, ("" if current.endswith("\n") else "\n") + "\n".join(missing) + "\n")


def ensure_store(root):
    """Create .claude/memory/ with records/, index.md, log.md and .gitignore if missing. Leaves existing files
    alone."""
    os.makedirs(records_dir(root), exist_ok=True)
    ensure_gitignore(root)
    if not os.path.exists(os.path.join(memory_dir(root), "index.md")):
        rebuild_index(root)
    if not os.path.exists(os.path.join(memory_dir(root), "log.md")):
        _write_text(os.path.join(memory_dir(root), "log.md"), LOG_HEADER)
    return memory_dir(root)


# ---------------------------------------------------------------------------------------------------------------
# Stores left in subfolders

# Folders never searched for a stray store: dependencies, build output, and any folder starting with "."
_SKIP_DIRS = {"node_modules", "vendor", "venv", "env", "dist", "build", "target", "out", "coverage", "Pods",
              "__pycache__", "bower_components", "site-packages"}
STRAY_SEARCH_LIMIT = 5000  # folders looked at, at most: a session start must stay fast in a large repository


def stray_stores(root, limit=STRAY_SEARCH_LIMIT):
    """Folders under a git root, other than the root, that hold a store with records: left there by an older
    version, which kept the store in the folder Claude was started in. A nested repository is its own project and
    is not searched; nor are dependency, build and dot folders."""
    if not os.path.exists(os.path.join(root, ".git")):
        return []
    found, seen = [], 0
    for folder, dirs, _ in os.walk(root):
        seen += 1
        if seen > limit:
            break
        if folder != root and os.path.isdir(records_dir(folder)):
            if any(n.endswith(".md") and not n.startswith(".") for n in os.listdir(records_dir(folder))):
                found.append(folder)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in _SKIP_DIRS
                         and not os.path.exists(os.path.join(folder, d, ".git")))
    return found


def _under(prefix, pattern):
    """A path glob of a record kept in <prefix>/, made relative to the root: "src/**" is "web/src/**", and
    "*.sql" (a name anywhere in that folder) is "web/**/*.sql"."""
    pattern = pattern.strip().lstrip("/")
    if not pattern:
        return pattern
    if "/" not in pattern.rstrip("/") and not pattern.startswith("**"):
        return "%s/**/%s" % (prefix, pattern)
    return "%s/%s" % (prefix, pattern)


_PATH_TOOLS = {"edit", "write", "multiedit", "notebookedit", "read", "*"}


def adopt_stray_stores(root):
    """Move the records of each stray store (see stray_stores) into the root's store, with their paths made
    relative to the root, so a session started anywhere in the repository sees them. A record the root already
    has (same id) keeps the root's copy. Both logs say what moved; the stray store is left with an empty index.
    Returns one line per store moved, for the session start. A stray store may hold records/ alone, with no
    index.md or log.md (both are written fresh), and files named otherwise than their ids: each file read is the
    file removed."""
    notes = []
    for folder in stray_stores(root):
        prefix = os.path.relpath(folder, root).replace(os.sep, "/")
        moved = 0
        with _locked(root):
            ensure_store(root)
            have = {r["id"] for r in load_records(root)}
            for path, rec in record_files(folder):
                if rec["id"] not in have:
                    rec["applies"]["paths"] = [_under(prefix, p) for p in rec["applies"]["paths"]]
                    tools = []
                    for pattern in rec["applies"]["tools"]:
                        name, sep, rest = pattern.partition(":")
                        if sep and rest.strip() and rest.strip() != "*" and name.strip().lower() in _PATH_TOOLS:
                            pattern = "%s:%s" % (name, _under(prefix, rest))
                        tools.append(pattern)
                    rec["applies"]["tools"] = tools
                    write_record(root, rec)
                    append_log(root, "moved-in", rec["id"], "from %s/.claude/memory/" % prefix)
                    have.add(rec["id"])
                    moved += 1
                try:
                    os.unlink(path)
                except FileNotFoundError:
                    pass  # removed meanwhile: nothing left to move
            rebuild_index(root)
        rebuild_index(folder, [])
        _append_text(os.path.join(memory_dir(folder), "log.md"),
                     "- %s moved-out: the records here now live in %s/.claude/memory/ (the repository's top)\n"
                     % (now_utc(), os.path.relpath(root, folder).replace(os.sep, "/")))
        notes.append("Moved %d record%s from %s/.claude/memory/ into the project's store at the repository's top, "
                     "so sessions started anywhere in it see them." % (moved, "" if moved == 1 else "s", prefix))
    return notes


# ---------------------------------------------------------------------------------------------------------------
# Records as dicts


def new_id(kind, what, when, salt=""):
    digest = hashlib.sha1("\n".join((kind, what, when, salt)).encode("utf-8")).hexdigest()
    return "%s-%s-%s" % (_ID_PREFIX[kind], when[:10].replace("-", ""), digest[:6])


def new_record(kind, what, why="", who="claude", said="", session="", paths=(), tasks=(), tools=(),
               until="never", enforce="remind", when=None, rec_id=None, by=""):
    """Build a complete, active record. It is not written: pass it to add_record or write_record. by is who said
    it, by name ("Mira", "Sara, Mira"), when known."""
    when = when or now_utc()
    if kind not in KINDS:
        raise ValueError("kind must be one of %s, not %r" % ("|".join(KINDS), kind))
    rec = {
        "id": rec_id or new_id(kind, what, when, session),
        "kind": kind, "what": what, "why": why,
        "source": {"who": who, "by": by, "when": when, "session": session, "said": said},
        "applies": {"paths": list(paths), "tasks": list(tasks), "tools": list(tools)},
        "until": until, "status": "active", "superseded_by": "", "breaches": 0, "enforce": enforce,
    }
    validate(rec)
    return rec


def get_field(rec, field):
    value = rec
    for part in field.split("."):
        value = value[part]
    return value


def set_field(rec, field, value):
    if field not in _FIELD_TYPES:
        raise ValueError("unknown field %r" % field)
    parts = field.split(".")
    target = rec
    for part in parts[:-1]:
        target = target.setdefault(part, {})
    target[parts[-1]] = value


def _check_id(rec_id):
    if not isinstance(rec_id, str) or not _ID_RE.match(rec_id):
        raise ValueError("bad record id %r: lower-case letters, digits and dashes only" % (rec_id,))


def validate(rec):
    """Raise ValueError if rec is not a complete, well-formed record."""
    for field, kind in FIELDS:
        try:
            value = get_field(rec, field)
        except (KeyError, TypeError):
            raise ValueError("missing field %r" % field)
        if kind is list:
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ValueError("%s must be a list of strings" % field)
        elif kind is int:
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("%s must be a whole number, 0 or more" % field)
        elif not isinstance(value, str):
            raise ValueError("%s must be a string" % field)
    _check_id(rec["id"])
    for field, allowed in (("kind", KINDS), ("status", STATUSES), ("source.who", WHO), ("enforce", ENFORCE)):
        if get_field(rec, field) not in allowed:
            raise ValueError("%s must be one of %s, not %r" % (field, "|".join(allowed), get_field(rec, field)))
    if not _WHEN_RE.match(rec["source"]["when"]):
        raise ValueError("source.when must be an ISO UTC time like 2026-12-07T12:30:30Z")
    if not rec["what"].strip():
        raise ValueError("what must not be empty")
    if not rec["until"].strip():
        raise ValueError('until must be a condition, or "never"')
    if rec["superseded_by"]:
        _check_id(rec["superseded_by"])
    if rec["status"] == "superseded" and not rec["superseded_by"]:
        raise ValueError("a superseded record needs superseded_by")


# ---------------------------------------------------------------------------------------------------------------
# Writing records


def _quote(value):
    return json.dumps(value, ensure_ascii=False)


def _stable(text):
    """Scrub one string so that the whole-file scrub at write time can't change it again once it is quoted."""
    text = scrub(text)
    if scrub(_quote(text)) != _quote(text):
        return REMOVED
    return text


def _clean(rec):
    """A copy of rec with every string scrubbed."""
    rec = copy.deepcopy(rec)
    for field, kind in FIELDS:
        try:
            value = get_field(rec, field)
        except (KeyError, TypeError):
            continue
        if kind is str and isinstance(value, str):
            set_field(rec, field, _stable(value))
        elif kind is list and isinstance(value, list):
            set_field(rec, field, [_stable(v) if isinstance(v, str) else v for v in value])
    return rec


def _yaml_value(value):
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        return _quote(value)
    if _PLAIN_RE.match(value) and value not in _YAML_WORDS:
        return value
    return _quote(value)


def render_record(rec):
    lines = ["---"]
    parent = None
    for field, _ in FIELDS:
        if "." in field:
            head, name = field.split(".", 1)
            if head != parent:
                lines.append(head + ":")
                parent = head
            lines.append("  %s: %s" % (name, _yaml_value(get_field(rec, field))))
        else:
            parent = None
            lines.append("%s: %s" % (field, _yaml_value(rec[field])))
    lines.append("---")
    lines.append("")
    lines.append("# " + _one_line(rec["what"]))
    if rec["why"].strip():
        lines.append("")
        lines.append("Why: " + _one_line(rec["why"], 400))
    lines.append("")
    lines.append("Source: %s, %s." % (source_label(rec), rec["source"]["when"]))
    lines.append("")
    return "\n".join(lines)


def source_label(rec):
    """ "person (Mira)": who said it, with the name when it is known; "person" when not."""
    src = rec["source"]
    by = _one_line(src.get("by") or "", 80)
    return "%s (%s)" % (src["who"], by) if by else src["who"]


_TASK_FILLER = {"run", "exec", "run-script", "x", "--"}
MAX_IMPLIED_TASKS = 6


def _command_patterns(rec):
    """The command patterns a record is about: its Bash patterns in applies.tools ("Bash:git log main*" is
    "git log main*"), or, for a never-rule saved without applies, the commands its what names
    (enforce.named_commands: "Never run git stash in this repo" is "git stash"; also for a rule with a condition,
    which is reminded with these words though not enforced)."""
    patterns = []
    for pattern in (rec.get("applies") or {}).get("tools") or []:
        name, sep, rest = pattern.partition(":")
        if name.strip().lower() == "bash" and sep:
            import scopes  # scopes imports store: imported here, when it is needed
            patterns.append(" ".join(scopes.split_pattern(rest)))
    if patterns or rec.get("kind") == "failure":
        return patterns
    import enforce  # enforce imports store: imported here, when it is needed
    return enforce.named_commands(rec)


def implied_tasks(rec):
    """Task words for a record about a command: the subcommand and argument words of its patterns, never the
    program, an option or filler ("Bash:git log main*" gives log and main, "Bash:git push --force*" push). With them
    the record comes back with a prompt that names them ("the last commits on the main branch", "push my commit"),
    before the command is tried, not only as it runs. Two kinds get them: a failure record scoped only to Bash
    commands, and a never-rule (enforce.is_never_rule) with Bash patterns or a command named in its what ("Never
    force-push to main" gives push and main). [] for any other record, and for one that has task words or paths."""
    a = rec.get("applies") or {}
    if a.get("tasks") or a.get("paths"):
        return []
    if rec.get("kind") != "failure":
        import enforce
        if not enforce.is_never_rule(rec):
            return []
        if enforce.is_code_rule(rec):  # a rule about code: the folders and code words it names
            return enforce.code_rule_words(rec)[:MAX_IMPLIED_TASKS]
    words = []
    for pattern in _command_patterns(rec):
        for word in pattern.split()[1:]:
            word = os.path.basename(word.rstrip("*").rstrip("/")).lower()
            if (len(word) < 3 or word in _TASK_FILLER or word.startswith("-") or "=" in word or "." in word
                    or any(c in word for c in "*?[]")):
                continue
            if word not in words:
                words.append(word)
    return words[:MAX_IMPLIED_TASKS]


def stored_implied_tasks(rec):
    """The implied task words to write into the record itself: only for a record already scoped to commands
    (applies.tools), where they change nothing else. A project-wide never-rule keeps applies empty, so it is still
    shown at every session start; its words are matched at prompt time (prompt_submit.task_records)."""
    return implied_tasks(rec) if (rec.get("applies") or {}).get("tools") else []


def fill_implied_tasks(root):
    """At session start: give active records saved before they had implied task words their words, once, logged as
    "updated". The ids updated."""
    updated = []
    with _locked(root):
        for rec in load_records(root, status="active"):
            tasks = stored_implied_tasks(rec)
            if not tasks:
                continue
            rec["applies"]["tasks"] = tasks
            write_record(root, rec)
            append_log(root, "updated", rec["id"], "task words %s, from its commands" % ", ".join(tasks))
            updated.append(rec["id"])
        if updated:
            rebuild_index(root)
    return updated


def write_record(root, rec):
    """Scrub, check and write one record to records/<id>.md. Returns the record as written. A failure record
    saved with command patterns but no task words gets them, and so does a never-rule scoped to commands
    (stored_implied_tasks)."""
    rec = _clean(rec)
    tasks = stored_implied_tasks(rec)
    if tasks:
        rec["applies"]["tasks"] = tasks
    validate(rec)
    _write_text(record_path(root, rec["id"]), render_record(rec))
    return rec


# ---------------------------------------------------------------------------------------------------------------
# Reading records


_DECODER = json.JSONDecoder()


def _strip_comment(text):
    return text.split(" #", 1)[0].rstrip() if " #" in text else text


def _parse_scalar(text):
    text = text.strip()
    if text == "":
        return None
    if text[0] == '"':
        try:
            return _DECODER.raw_decode(text)[0]  # ignores a trailing "  # comment"
        except ValueError:
            return _strip_comment(text).strip('"')
    if text[0] == "'":
        m = re.match(r"^'((?:[^']|'')*)'", text)
        return m.group(1).replace("''", "'") if m else text[1:]
    if text[0] == "[":
        try:
            value = _DECODER.raw_decode(text)[0]
            if isinstance(value, list):
                return [str(v) for v in value]
        except ValueError:
            pass
        text = _strip_comment(text)
        inner = text[1:-1] if text.endswith("]") else text[1:]
        return [v for v in (_parse_scalar(p) for p in inner.split(",")) if v not in (None, "")]
    text = _strip_comment(text)
    if re.match(r"^-?\d+$", text):
        return int(text)
    if text in ("null", "~", ""):
        return None
    return text


def parse_frontmatter(text):
    """Parse the frontmatter block at the top of text into a dict. Raises ValueError if there is none."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("no frontmatter")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise ValueError("frontmatter is not closed")
    data = {}
    parent = None   # the mapping a nested line belongs to
    pending = None  # (mapping, key) waiting for a block list
    for raw in lines[1:end]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        line = raw.strip()
        if line.startswith("- ") or line == "-":
            if pending is None:
                continue
            mapping, key = pending
            if not isinstance(mapping.get(key), list):
                mapping[key] = []
            item = _parse_scalar(line[1:])
            if item not in (None, ""):
                mapping[key].append(str(item))
            continue
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        key = key.strip()
        target = data if indent == 0 or parent is None else parent
        value = _parse_scalar(rest)
        if indent == 0:
            parent = None
        if value is None:
            target[key] = {} if indent == 0 else None
            if indent == 0:
                parent = target[key]
            pending = (target, key)
        else:
            target[key] = value
            pending = None
    return data


def _coerce(data):
    """Turn parsed frontmatter into a complete record, filling defaults for missing fields."""
    rec = {"id": "", "kind": "", "what": "", "why": "",
           "source": {"who": "claude", "by": "", "when": "", "session": "", "said": ""},
           "applies": {"paths": [], "tasks": [], "tools": []},
           "until": "never", "status": "active", "superseded_by": "", "breaches": 0, "enforce": "remind"}
    for field, kind in FIELDS:
        try:
            value = get_field(data, field)
        except (KeyError, TypeError):
            continue
        if value is None or value == {}:
            continue
        if kind is list:
            value = [str(v) for v in value] if isinstance(value, list) else [str(value)]
        elif kind is int:
            try:
                value = int(value)
            except (TypeError, ValueError):
                value = 0
        else:
            value = str(value)
        set_field(rec, field, value)
    return rec


def read_record(path):
    with open(path, encoding="utf-8") as f:
        rec = _coerce(parse_frontmatter(f.read()))
    validate(rec)
    return rec


def get_record(root, rec_id):
    """The record with this id, or None if there is none (or it can't be read)."""
    path = record_path(root, rec_id)
    if not os.path.exists(path):
        return None
    try:
        return read_record(path)
    except (OSError, ValueError):
        return None


def record_files(root):
    """(path, record) for every record file that reads cleanly, by file name. A file may be named otherwise than
    its id (a store put together by hand)."""
    folder = records_dir(root)
    if not os.path.isdir(folder):
        return []
    out = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".md") or name.startswith("."):
            continue
        path = os.path.join(folder, name)
        try:
            out.append((path, read_record(path)))
        except (OSError, ValueError, UnicodeDecodeError):
            continue  # a broken or hand-mangled file must never stop a hook
    return out


def load_records(root, status=None):
    """Every record that reads cleanly, sorted by file name (the id). Pass status="active" for only the active ones."""
    return [rec for _, rec in record_files(root) if status is None or rec["status"] == status]


# ---------------------------------------------------------------------------------------------------------------
# Changing records


def update_field(root, rec_id, field, value):
    """Set one field (dotted for nested: "source.who", "applies.paths") of a stored record. Returns the record."""
    with _locked(root):
        rec = _update_field(root, rec_id, field, value)
        rebuild_index(root)
        return rec


def _update_field(root, rec_id, field, value):
    rec = get_record(root, rec_id)
    if rec is None:
        raise KeyError("no record %r" % rec_id)
    if field == "id":
        raise ValueError("a record's id can't change")
    set_field(rec, field, value)
    return write_record(root, rec)


def append_log(root, event, rec_id, note="", sep=": "):
    """Append one line to log.md: time, event, record id and an optional note (after sep)."""
    if not _EVENT_RE.match(event or ""):
        raise ValueError("bad log event %r" % (event,))
    _check_id(rec_id)
    path = os.path.join(memory_dir(root), "log.md")
    if not os.path.exists(path):
        _write_text(path, LOG_HEADER)
    line = "- %s %s %s" % (now_utc(), event, rec_id)
    if note:
        line += sep + _one_line(scrub(note), 300)  # scrub before joining lines: .env lines are found by line
    _append_text(path, line + "\n")


def add_record(root, rec, supersedes=None):
    """Store a new record. If an active record has the same subject (or supersedes names one), the new record
    replaces it: the old one is marked superseded, so the memory never holds two lines that contradict each other.
    A rule that blocks, or a never-rule already broken, is kept instead (holds_block): the new record is saved
    beside it, and kept_line says so. A record whose id is already stored updates that record instead.
    Returns (record, superseded record or None)."""
    with _locked(root):
        ensure_store(root)
        records = load_records(root)
        if any(r["id"] == rec["id"] for r in records):
            # The same id is the same record (ids hash what, when and session): update it in place, e.g. to add
            # the reason the person gave in their next message.
            rec = write_record(root, rec)
            append_log(root, "updated", rec["id"], "%s: %s" % (rec["kind"], rec["what"]))
            rebuild_index(root)
            return rec, None
        olds = []
        if supersedes:
            olds = [r for r in records if r["id"] == supersedes and r["status"] == "active"]
        olds += [r for r in find_all_same_subject(rec, records) if r not in olds]
        rec = write_record(root, rec)
        olds = _supersede(root, rec, olds, "added")
        rebuild_index(root)
        return rec, (olds[0] if olds else None)


def import_record(root, rec, note="", event="added"):
    """Store a record imported from a line the person wrote (written.py). Unlike add_record it supersedes nothing:
    the line stands beside the records, as it stands in CLAUDE.md. event: "re-imported" for a line put back after
    its record was retired. Returns the record as written."""
    with _locked(root):
        ensure_store(root)
        rec = write_record(root, rec)
        append_log(root, event, rec["id"], "%s: %s%s" % (rec["kind"], rec["what"], (" (%s)" % note) if note else ""))
        rebuild_index(root)
        return rec


def _carry_failure_patterns(root, rec, olds):
    """A failure record that rewords an older failure keeps the older one's Bash patterns as well: they are what
    brought it back before the same command (and what a repeat is checked against), and a rewording, by Claude or
    by the person, may name the command another way. A rule never gets them: it may narrow what it forbids."""
    if rec.get("kind") != "failure":
        return
    import scopes  # scopes imports store: imported here, when it is needed
    tools = list(rec["applies"].get("tools") or [])
    seen = {" ".join(scopes.split_pattern(t)) for t in tools}
    for old in olds:
        if old.get("kind") != "failure":
            continue
        for tool in (old.get("applies") or {}).get("tools") or []:
            name, sep, rest = tool.partition(":")
            if name.strip().lower() == "bash" and sep and " ".join(scopes.split_pattern(tool)) not in seen:
                tools.append(tool)
                seen.add(" ".join(scopes.split_pattern(tool)))
    if tools != list(rec["applies"].get("tools") or []):
        rec["applies"]["tools"] = tools
        rec.update(write_record(root, rec))


def holds_block(rec):
    """True for a rule that blocks, or a never-rule already broken: a record that would supersede it does not.
    Only the person ends it: unblock, or retire."""
    if rec.get("enforce") == "block":
        return True
    import enforce  # enforce imports store: imported here, when it is needed
    return int(rec.get("breaches") or 0) > 0 and enforce.is_never_rule(rec)


_KEPT_NOTE = "blocking: a superseding record does not end a block; %s is saved beside it"
_KEPT_RE = re.compile(r"^- \S+ kept ([a-z][a-z0-9-]+) blocking: .*; ([a-z][a-z0-9-]+) is saved beside it")


def _supersede(root, rec, olds, event):
    """Log the new record ("added ... replaces X") and mark each old one superseded by it ("superseded X by Y").
    An old one that holds a block (holds_block) is kept, active and as it was, and logged so ("kept X blocking:
    ..."): unblock lets the new record replace it then. Returns the records superseded."""
    kept = [o for o in olds if holds_block(o)]
    olds = [o for o in olds if o not in kept]
    _carry_failure_patterns(root, rec, olds)
    note = "%s: %s" % (rec["kind"], rec["what"])
    if olds:
        note += " (replaces %s)" % ", ".join(o["id"] for o in olds)
    append_log(root, event, rec["id"], note)
    for old in olds:
        old["status"] = "superseded"
        old["superseded_by"] = rec["id"]
        write_record(root, old)
        append_log(root, "superseded", old["id"], "by %s: %s" % (rec["id"], rec["what"]))
    for old in kept:
        append_log(root, "kept", old["id"], _KEPT_NOTE % rec["id"], sep=" ")
    rec["_replaced"] = olds  # for replaced_line(); _clean() leaves it out of any later write
    rec["_kept"] = kept  # for kept_line()
    return olds


def kept_line(rec):
    """One line for each blocking rule the record would have replaced but did not, or "" when none."""
    lines = []
    for old in rec.get("_kept") or []:
        if old.get("enforce") == "block":
            held = "%s blocks and stays so" % old["id"]
        else:
            held = "%s was broken %d time%s and stays as it is" % (old["id"], old["breaches"],
                                                                  "" if old["breaches"] == 1 else "s")
        lines.append('never-say-it-twice: %s until the person runs /never-say-it-twice:unblock %s; after that the new '
                     'record replaces it. %s is saved beside it; %s ("%s") stays active.' % (
                         held, old["id"], rec["id"], old["id"], _one_line(old["what"], 80)))
    return "\n".join(lines)


def kept_beside(root, rec_id):
    """The newest active record saved while rec_id blocked, that would have replaced it (log.md "kept"), or None."""
    path = os.path.join(memory_dir(root), "log.md")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        newer = [m.group(2) for m in map(_KEPT_RE.match, f) if m and m.group(1) == rec_id]
    for new_id in reversed(newer):
        new = get_record(root, new_id)
        if new is not None and new["status"] == "active":
            return new
    return None


def replaced_line(rec):
    """One line saying what the record replaced, or "" when it replaced nothing."""
    olds = rec.get("_replaced") or []
    if not olds:
        return ""
    return "never-say-it-twice: %s replaces %s, now superseded." % (
        '%s ("%s")' % (rec["id"], _one_line(rec["what"], 80)),
        " and ".join('%s ("%s")' % (o["id"], _one_line(o["what"], 80)) for o in olds))


def logged_ids(root, event="added"):
    """Ids that log.md shows with this event."""
    path = os.path.join(memory_dir(root), "log.md")
    if not os.path.exists(path):
        return set()
    pattern = re.compile(r"^- \S+ " + re.escape(event) + r" ([a-z][a-z0-9-]+)")
    with open(path, encoding="utf-8") as f:
        return {m.group(1) for m in map(pattern.match, f) if m}


def register_written(root, path):
    """Take in a record file that Claude wrote itself: fill what can be filled, check it, rewrite it in the
    standard form (scrubbed), name the file after its id, log it as added the first time, supersede an older record
    about the same subject, and rebuild index.md. Raises ValueError when the record can't be fixed.
    Returns (record, superseded record or None, True if it was new)."""
    with _locked(root):
        with open(path, encoding="utf-8") as f:
            rec = _coerce(parse_frontmatter(f.read()))
        stem = os.path.basename(path)[:-3]
        if not _ID_RE.match(rec["id"] or ""):
            if not _ID_RE.match(stem):
                raise ValueError("bad id %r: use a kind prefix, the date and a short code, like dec-20261207-a1b2c3"
                                 % rec["id"])
            rec["id"] = stem
        if not rec["source"]["when"]:
            rec["source"]["when"] = now_utc()
        rec = write_record(root, rec)  # validates; scrubbed and in the standard form
        if stem != rec["id"] and os.path.abspath(path) != record_path(root, rec["id"]):
            os.unlink(path)
        is_new = rec["id"] not in logged_ids(root)
        olds = []
        if rec["status"] != "active" and rec["id"] not in logged_ids(root, rec["status"]):
            note = ("by " + rec["superseded_by"]) if rec["superseded_by"] else "marked by hand"
            append_log(root, rec["status"], rec["id"], note)
        if is_new:
            if rec["status"] == "active":
                olds = find_all_same_subject(rec, [r for r in load_records(root) if r["id"] != rec["id"]])
            olds = _supersede(root, rec, olds, "added")
        rebuild_index(root)
        return rec, (olds[0] if olds else None), is_new


def retire(root, rec_id, reason="", status="retired"):
    """End a record: retired (its until condition was met, or it was dropped) or stale (the code moved)."""
    if status not in ("retired", "stale"):
        raise ValueError("status must be retired or stale")
    with _locked(root):
        rec = _update_field(root, rec_id, "status", status)
        append_log(root, status, rec_id, reason)
        rebuild_index(root)
        return rec


# ---------------------------------------------------------------------------------------------------------------
# Breaches and blocks

BLOCK_AT = 2  # breaches after which a rule stops reminding and starts blocking


def record_breach(root, rec_id, session, action, ran=True):
    """Count one breach of a rule: breaches + 1, logged with the session and what was run (ran=False: action is
    what the person said, as 'said by the person "..."'). At BLOCK_AT the rule's enforce becomes block. Returns the
    record as stored."""
    with _locked(root):
        rec = get_record(root, rec_id)
        if rec is None:
            raise KeyError("no record %r" % rec_id)
        rec["breaches"] = int(rec["breaches"] or 0) + 1
        switched = rec["breaches"] >= BLOCK_AT and rec["enforce"] != "block"
        if switched:
            rec["enforce"] = "block"
        rec = write_record(root, rec)
        append_log(root, "breach", rec_id, "session %s%s %s (breach %d)" % (session or "-", " ran" if ran else ":",
                                                                           action, rec["breaches"]))
        if switched:
            append_log(root, "enforce-block", rec_id, "broken %d times: from now on it blocks instead of reminding"
                       % rec["breaches"])
        rebuild_index(root)
        return rec


def log_block(root, tool_name, action, rec_ids):
    """Append "Blocked <tool> <input summary> because of <id>." to log.md."""
    for rec_id in rec_ids:
        _check_id(rec_id)
    path = os.path.join(memory_dir(root), "log.md")
    if not os.path.exists(path):
        _write_text(path, LOG_HEADER)
    _append_text(path, "- %s Blocked %s %s because of %s.\n" % (
        now_utc(), tool_name, _one_line(scrub(action), 200), ", ".join(rec_ids)))


def unblock(root, rec_id, reason=""):
    """The person decided the rule is wrong to block: enforce back to remind, breaches back to 0."""
    with _locked(root):
        rec = get_record(root, rec_id)
        if rec is None:
            raise KeyError("no record %r" % rec_id)
        before = (rec["enforce"], rec["breaches"])
        rec["enforce"], rec["breaches"] = "remind", 0
        rec = write_record(root, rec)
        append_log(root, "unblocked", rec_id, "was %s with %d breaches%s" % (before[0], before[1],
                                                                            ("; " + reason) if reason else ""))
        new = kept_beside(root, rec_id) if rec["status"] == "active" else None
        if new is not None:  # saved to replace it while it blocked: it replaces it now
            rec["status"], rec["superseded_by"] = "superseded", new["id"]
            rec = write_record(root, rec)
            append_log(root, "superseded", rec_id, "by %s: %s (saved while it blocked)" % (new["id"], new["what"]))
            rec["_replaced_by"] = new
        rebuild_index(root)
        return rec, before


# ---------------------------------------------------------------------------------------------------------------
# index.md


def _one_line(text, limit=100):
    line = " ".join(text.split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def scope_words(rec):
    """Where a record applies, in a few words."""
    applies = rec["applies"]
    parts = []
    for label, items in (("", applies["paths"]), ("", applies["tools"]), ("task: ", applies["tasks"])):
        if items:
            shown = ", ".join(items[:2]) + (" +%d" % (len(items) - 2) if len(items) > 2 else "")
            parts.append(label + shown)
    return _one_line("; ".join(parts), 60) if parts else "everywhere"


def render_rule_file(rec):
    """A native Claude Code rule (.claude/rules/<id>.md) for a record scoped to paths: Claude Code loads it by
    itself when it works on a matching file."""
    lines = ["---", "paths:"] + ["  - " + _quote(p) for p in rec["applies"]["paths"]] + ["---", "",
             RULE_MARKER % rec["id"], "", "# " + _one_line(rec["what"], 200), ""]
    if rec["why"].strip():
        lines += ["Why: " + _one_line(rec["why"], 400), ""]
    src = rec["source"]
    said = (' They said: "%s"' % _one_line(src["said"], 300)) if src["said"].strip() else ""
    lines += ["Source: %s, %s.%s" % (source_label(rec), src["when"], said), ""]
    return "\n".join(lines)


def sync_rule_files(root, records=None):
    """Keep .claude/rules/<id>.md in step with the records: one file per active record with applies.paths, and
    none for a record that is retired, superseded, stale or no longer scoped to paths. Only files this plugin wrote
    (they carry its marker line) are ever changed or removed."""
    if records is None:
        records = load_records(root)
    folder = rules_dir(root)
    wanted = {r["id"]: r for r in records if r["status"] == "active" and r["applies"]["paths"]}
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            rec_id = name[:-3] if name.endswith(".md") else None
            if not rec_id or not _ID_RE.match(rec_id) or rec_id in wanted:
                continue
            path = os.path.join(folder, name)
            try:
                with open(path, encoding="utf-8") as f:
                    ours = (RULE_MARKER % rec_id) in f.read()
            except OSError:
                continue
            if ours:
                os.unlink(path)
    for rec_id, rec in wanted.items():
        path = os.path.join(folder, rec_id + ".md")
        text = render_rule_file(rec)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                current = f.read()
            if current == scrub(text):
                continue
            if (RULE_MARKER % rec_id) not in current:
                continue  # a file of the person's own with the same name: leave it alone
        _write_text(path, text)


def rebuild_index(root, records=None):
    """Rewrite index.md from the active records, and keep the .claude/rules/ files in step."""
    if records is None:
        records = load_records(root)
    sync_rule_files(root, records)
    active = [r for r in records if r["status"] == "active"]
    active.sort(key=lambda r: (KINDS.index(r["kind"]), r["id"]))
    lines = ["- [%s](records/%s.md) · %s · %s · %s · %s" % (r["id"], r["id"], r["kind"], scope_words(r),
                                                          _one_line(r["what"]), source_label(r)) for r in active]
    _write_text(os.path.join(memory_dir(root), "index.md"),
                INDEX_HEADER + ("\n".join(lines) if lines else "_No active records yet._") + "\n")


# ---------------------------------------------------------------------------------------------------------------
# Same subject: so a new record supersedes an old one instead of sitting next to it


# Words that say nothing about a subject. Number words go like digits ("one layout pass").
_STOPWORDS = set("""
a an the and or but if then else when while for to of in on at by with without from into onto over under about
as is are was were be been being do does did done doing have has had it its this that these those there here
we you i me my our your they them their he she his her not no never always only just also all any some every
each other than too very can could should would must may might shall will wont dont doesnt cant isnt use uses
used using make makes made please keep stop start instead via per so such what which who how why where again
one two three four five six seven eight nine ten
""".split())


def normalise_path(path):
    path = path.strip().replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    path = re.sub(r"/+", "/", path)
    for tail in ("/**/*", "/**", "/*", "/"):
        if path.endswith(tail) and len(path) > len(tail):
            path = path[: -len(tail)]
    return path


def normalise_tool(pattern):
    """'Bash:git  push --force*' -> ('bash', 'git push --force'); 'Edit' -> ('edit', '')."""
    tool, _, command = pattern.partition(":")
    command = " ".join(command.replace("*", " ").split())
    return tool.strip().lower(), command.lower()


def nfc(text):
    """text in one Unicode form: "č" typed as c and a combining caron is the precomposed "č". For comparing only;
    a record keeps its text as given."""
    return unicodedata.normalize("NFC", text or "")


def topic_words(text):
    words = set()
    for word in re.findall(r"\w+", nfc(text).lower().replace("'", "")):  # letters of any script: č, ш, ü
        if len(word) < 3 or word in _STOPWORDS or word.isdigit():
            continue
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.add(word)
    return words


_EDGE_PUNCT = "`'\"“”‘’()[]{}<>,;:!?*"


def _chunks(text):
    """The whitespace-separated words of text, lower case, without the quotes and punctuation around them (a dot
    only at the end: "v2." is v2, "3.11" stays). NFC first, so a word with a combining mark and its precomposed
    twin are one chunk, digits or not."""
    out = []
    for raw in nfc(text).lower().replace("’", "'").split():
        word = raw.strip(_EDGE_PUNCT).rstrip(".").strip(_EDGE_PUNCT)
        if word:
            out.append(word)
    return out


def subject_words(text):
    """The words a record is about (topic_words), where a word holding a digit counts whole, as written:
    "folder-1", "v2", "3001" and "2026-12-08" are subject words of their own, never dropped and never split from
    their letters, so "folder-1" and "folder-2" are two things."""
    words = set()
    for chunk in _chunks(text):
        if any(c.isdigit() for c in chunk):
            words.add(chunk)
        else:
            words |= topic_words(chunk)
    return words


# Pairs of words that say yes or no to the same thing: swapping one for the other says the record again, turned.
POLARITY = (
    ("always", "never"), ("tabs", "spaces"), ("tab", "space"), ("on", "off"), ("enable", "disable"),
    ("enabled", "disabled"), ("allow", "forbid"), ("allowed", "forbidden"), ("allow", "disallow"),
    ("allowed", "disallowed"),
)
_NUMBER = re.compile(r"^v?\d+(?:[.,:/-]\d+)*$")


def _member(word, group):
    """word in group, also as topic_words cut it ("postgre" for postgres)."""
    return word in group or word + "s" in group


def _is_number(word):
    """3001, 2, 4.2, v18, 2026-12-08: a number or a version, with no letters other than a leading v."""
    return bool(_NUMBER.match(word))


def _swap_is_a_value(word_a, word_b, words_before):
    """Whether swapping word_a for word_b keeps the subject: both numbers, both members of one ALTERNATIVES group,
    a POLARITY pair, or a choosing verb (use, prefer, switch to, choose) up to three words before it."""
    a, b = _normal_word(word_a), _normal_word(word_b)
    if _is_number(a) and _is_number(b):
        return True
    if any(_member(a, group) and _member(b, group) for group, _ in ALTERNATIVES):
        return True
    if (a, b) in POLARITY or (b, a) in POLARITY:
        return True
    return _chooses(list(words_before) + [a], len(words_before))


def _one_word_swap(text_a, text_b, words_a, words_b):
    """(word of a, word of b, the words before it in a) when the two texts differ in one word only: written word
    for word, the same but in one place ("Keep the hero image on the home page" / "... on the about page"); or
    by their subject words (subject_words), one each way ("Never edit migrations" / "Never edit vendor"). None
    otherwise, and when the word swapped is no subject word either way ("Don't" / "Never")."""
    chunks_a, chunks_b = _chunks(text_a), _chunks(text_b)
    if len(chunks_a) == len(chunks_b):
        places = [i for i, (x, y) in enumerate(zip(chunks_a, chunks_b)) if x != y]
        if len(places) == 1:
            i = places[0]
            if not subject_words(chunks_a[i]) and not subject_words(chunks_b[i]):
                return None  # "Don't" / "Never", "always" / "never": no subject word changed
            return chunks_a[i], chunks_b[i], chunks_a[max(0, i - 3):i]
    only_a, only_b = words_a - words_b, words_b - words_a
    if len(only_a) == 1 and len(only_b) == 1:
        word_a, word_b = next(iter(only_a)), next(iter(only_b))
        for i, chunk in enumerate(chunks_a):
            if chunk == word_a or word_a in subject_words(chunk):
                return word_a, word_b, chunks_a[max(0, i - 3):i]
        return word_a, word_b, []
    return None


# Tools that stand in for one another: choosing one is choosing against the others. "Use yarn" and "use pnpm" are
# the same subject (which package manager) though they share no word. (group words, a word one text must also have)
ALTERNATIVES = (
    ({"npm", "yarn", "pnpm", "bun"}, None),
    ({"pip", "poetry", "uv", "pipenv", "pdm", "conda"}, None),
    ({"jest", "vitest", "mocha", "jasmine", "ava"}, None),
    ({"pytest", "unittest", "nose", "nose2"}, None),
    ({"webpack", "vite", "rollup", "esbuild", "parcel", "turbopack"}, None),
    ({"prettier", "biome", "dprint"}, None),
    ({"black", "yapf", "autopep8"}, None),
    ({"tabs", "spaces"}, None),
    ({"camelcase", "snake_case", "pascalcase", "kebab"}, None),
    ({"typescript", "javascript"}, None),
    ({"prisma", "drizzle", "typeorm", "sequelize", "knex", "sqlalchemy"}, None),
    ({"docker", "podman"}, None),
    ({"mysql", "postgres", "postgresql", "sqlite", "mongodb"}, None),
    ({"single", "double"}, "quote"),
    ({"rebase", "squash"}, "merge"),
)
_NEGATORS = {"not", "never", "no", "dont", "avoid", "without", "instead", "over", "than", "stop", "nor", "except",
             "drop", "dropped", "replace", "replaced", "away"}
# Words that choose the tool up to three words after them: "use pnpm", "prefer vitest", "switch to drizzle", "we're
# on pnpm". The foreign use-verbs (tidy.FOREIGN_USE_VERBS: "koristimo pnpm", "wir verwenden pnpm") count too.
_CHOOSERS = {"use", "using", "uses", "prefer", "prefers", "preferred", "chose", "choose", "chosen", "pick", "picked",
             "adopt", "adopted"}
_CHOOSER_PAIRS = {("switch", "to"), ("switched", "to"), ("move", "to"), ("moved", "to"), ("go", "with"),
                  ("going", "with"), ("stick", "with"), ("stay", "on"), ("standardise", "on"),
                  ("standardize", "on"), ("standardised", "on"), ("standardized", "on")}
# A word after a tool that makes the tool the head of a command, not a choice: "pnpm test", "prisma db push",
# "docker compose up". An option ("prettier --write") and a script name ("pnpm db:push") do the same.
_SUBCOMMANDS = frozenset("""
    run exec test tests install i add remove rm ci dlx build dev start lint db migrate generate push pull compose up
    down init check format publish update upgrade audit studio introspect seed deploy watch serve preview typecheck
    why list ls outdated link unlink prune store config cache login logout create
""".split())
# Token kinds that stand for more than a word. Each still counts as a word of its sentence.
_CODE, _PATH, _SCRIPT, _OPTION = "\x00code", "\x00path", "\x00script", "\x00option"
_EDGE = "\"'*_()[]{}<>,;:!?.|"
Token = collections.namedtuple("Token", "word raw ends")  # ends: a comma, colon or sentence end follows it


def _normal_word(word):
    return {"postgresql": "postgres", "tab": "tabs", "space": "spaces"}.get(word, word)


def _sentences(text):
    """The text as sentences of Tokens. A backticked span of one word is that word, any other span _CODE (its
    text in raw); a path or file name (prisma/schema.prisma, vitest.config.ts, .prettierrc) _PATH; a script name
    (db:push) _SCRIPT; an option (--write) _OPTION."""
    text = re.sub(r"\bwe['’]?re\b", "we are", text.lower()).replace("’", "'").replace("-case", "case")
    sentences, current = [], []
    for m in re.finditer(r"`[^`]*`[^\s`]*|[^\s`]+", text):
        raw = m.group(0)
        tail = re.search(r"[^\w`/*]*$", raw).group(0)
        gap = re.match(r"\s*", text[m.end():]).group(0)
        ends_sentence = "\n" in gap or bool(re.search(r"[.!?;]", tail)) and (m.end() == len(text) or bool(gap))
        ends = ends_sentence or bool(re.search(r"[,:)\]—|]", tail))
        if raw.startswith("`"):
            inner = raw[1:raw.index("`", 1)].strip()
            if re.fullmatch(r"\w+", inner):
                current.append(Token(_normal_word(inner), inner, ends))
            elif inner:
                current.append(Token(_CODE, " ".join(inner.split()), ends))
        else:
            lead = raw.lstrip("\"'*_([{<")
            core = raw.strip(_EDGE)
            if not core:
                pass
            elif lead.startswith("-"):
                current.append(Token(_OPTION, core, ends))
            elif "/" in core or "." in core or (lead.startswith(".") and core):
                current.append(Token(_PATH, core, ends))
            elif ":" in core:
                current.append(Token(_SCRIPT, core, ends))
            else:
                words = re.findall(r"\w+", core.replace("'", ""))
                for i, word in enumerate(words):
                    current.append(Token(_normal_word(word), word, ends and i == len(words) - 1))
        if ends_sentence and current:
            sentences.append(current)
            current = []
    if current:
        sentences.append(current)
    return sentences


def _heads_command(sentence, i):
    """Whether the tool at sentence[i] is the first word of a command: "pnpm test", "pnpm db:push"."""
    if sentence[i].ends or i + 1 >= len(sentence):
        return False
    after = sentence[i + 1].word
    return after in (_SCRIPT, _OPTION) or after in _SUBCOMMANDS


_foreign_use = []  # tidy.FOREIGN_USE_VERBS compiled, once (tidy imports store, so not at import time)


def _chooses(words, i):
    """Whether a choosing word comes up to three words before words[i]."""
    if not _foreign_use:
        import tidy
        _foreign_use.append(re.compile(r"(?:%s)$" % tidy.FOREIGN_USE_VERBS))
    start = max(0, i - 3)
    if _CHOOSERS & set(words[start:i]) or any(_foreign_use[0].match(w) for w in words[start:i]):
        return True
    for j in range(max(1, start), i):
        if (words[j - 1], words[j]) in _CHOOSER_PAIRS or words[j] == "on" and words[max(0, j - 2):j] == ["we", "are"]:
            return True
    return False


def _lone_value(text):
    """The value of a "key: value" line when it is one word, a version after it allowed: "pnpm" from "Package
    manager: pnpm", "Package manager: pnpm, v9" (a table row of three cells) and "Database: PostgreSQL 16"."""
    m = re.match(r"^\s*(?:[-*+]|\d+[.)])?\s*[^:`]{1,60}:\s+(.+?)\s*$", text)
    value = m.group(1).split(",")[0].strip("`*_ .;!") if m else ""
    m = re.fullmatch(r"(\w+)(?:\s+\(?v?\d[\w.]*\)?)?", value)
    return _normal_word(m.group(1).lower()) if m else ""


def _phrase_start(sentence, i):
    """Where the phrase of sentence[i] starts: after the last comma, colon or the like before it."""
    j = i - 1
    while j >= 0 and not sentence[j].ends:
        j -= 1
    return j + 1


def choices(text):
    """{group index: (chosen words, rejected words)} for the ALTERNATIVES the text chooses among. A tool named
    counts only where the sentence is about choosing it:
    - a choosing word comes up to three words before it ("use pnpm", "switch to drizzle", "we're on pnpm"), or a
      negating word, which rejects it ("not npm", "instead of jest", "prefer vitest over jest");
    - or the sentence names two tools of the group ("Don't use npm, we use pnpm");
    - or it is the value of a table row or "key: value" line ("| Package manager | pnpm |", "Test runner: vitest");
    - or it ends a sentence of at most five words ("Run tests with jest", "pnpm only").
    Never as the first word of a command (`pnpm db:push`, "prisma db push", "prettier --write"), in a path or file
    name (prisma/schema.prisma, .prettierrc), or inside backticks with other words."""
    import tidy  # tidy imports store
    if tidy.is_row(text):
        text = tidy.row_body(text)
    sentences = _sentences(text)
    all_words = [t.word for sentence in sentences for t in sentence]
    value = _lone_value(text)
    out = {}
    for index, (group, needs) in enumerate(ALTERNATIVES):
        if needs and not any(w.startswith(needs) for w in all_words):
            continue
        chosen, rejected = set(), set()
        if value in group:
            chosen.add(value)
        for sentence in sentences:
            words = [t.word for t in sentence]
            named = [i for i, w in enumerate(words) if w in group and not _heads_command(sentence, i)]
            several = len({words[i] for i in named}) > 1
            for i in named:
                if _NEGATORS & set(words[max(0, i - 3):i]):
                    rejected.add(words[i])
                elif _chooses(words, i):
                    chosen.add(words[i])
                elif several or (len(words) <= 5 and words[i + 1:] in ([], ["only"])):
                    # Named, not chosen by a verb: a negation earlier in the phrase rejects it ("Never install
                    # packages with npm", "Use pnpm instead of npm or yarn").
                    negated = _NEGATORS & set(words[_phrase_start(sentence, i):i])
                    (rejected if negated else chosen).add(words[i])
        if chosen or rejected:
            out[index] = (chosen - rejected, rejected)
    return out


def text_commands(text):
    """The commands a text names: each backticked span of two or more words ("pnpm db:push" from "Never run
    `pnpm db:push`"), and a tool of ALTERNATIVES that heads a command outside backticks ("pnpm test")."""
    members = set().union(*(group for group, _ in ALTERNATIVES))
    out = set()
    for sentence in _sentences(text):
        for i, token in enumerate(sentence):
            if token.word == _CODE and len(token.raw.split()) > 1 and re.match(r"^[\w.-]+\s", token.raw):
                out.add(token.raw)
            elif token.word in members and _heads_command(sentence, i):
                out.add(token.raw + " " + sentence[i + 1].raw)
    return out


def _command_key(command):
    """(program, subcommand) of a command, its options and a "run" left out: "pnpm run test" and "pnpm test
    --watch" are ("pnpm", "test"), "git push -f" ("git", "push")."""
    words = command.split()
    rest = [w for w in words[1:] if not w.startswith("-")]
    if len(rest) > 1 and rest[0] == "run":
        rest = rest[1:]
    return words[0], (rest[0] if rest else "")


def _different_commands(text_a, text_b):
    """True when both texts name commands of one program and none of them has the other's subcommand: "never
    run pnpm db:push" / "always run pnpm check:links" are two subjects; "`git push --force`" / "`git push -f`"
    are not told apart here."""
    keys_a = {_command_key(c) for c in text_commands(text_a)}
    keys_b = {_command_key(c) for c in text_commands(text_b)}
    common = {p for p, _ in keys_a} & {p for p, _ in keys_b}
    if not common:
        return False
    return not any(pa == pb and (sa == sb or not sa or not sb) for pa, sa in keys_a for pb, sb in keys_b
                   if pa in common)


def choice_relation(text_a, text_b, choices_of=None):
    """"same" when both choose the same alternative, "conflict" when they choose differently (or one rejects
    what the other chooses), None when they name no common group of alternatives. choices_of: how to read a
    text's choices (by default choices; tidy.choices also rejects every member a never-statement forbids)."""
    choices_of = choices_of or choices
    a, b = choices_of(text_a), choices_of(text_b)
    relation = None
    for index in set(a) & set(b):
        (chosen_a, rejected_a), (chosen_b, rejected_b) = a[index], b[index]
        if (chosen_a & rejected_b) or (chosen_b & rejected_a) or (chosen_a and chosen_b and not chosen_a & chosen_b):
            return "conflict"
        if chosen_a & chosen_b or rejected_a & rejected_b:
            relation = "same"
    return relation


def subject(rec):
    """(paths, tools, topic words) of a record. A never-rule saved without applies is about the commands its what
    names (enforce.named_commands), as if they were its Bash patterns: "Never run `git push` to main" is
    ("bash", "git push main") and "Never force-push to main" ("bash", "git push --force main"), two rules that
    hold side by side, while "Never git push --force to main" says the second again. -f is spelled --force, as
    enforce matches it, so "Don't `git push -f` to main" is about the command "Never run `git push --force`" is."""
    applies = rec["applies"]
    tools = {normalise_tool(t) for t in applies["tools"] if t.strip()}
    if not tools and not applies["paths"] and rec.get("kind") != "failure":
        import enforce  # enforce imports store: imported here, when it is needed
        tools = {("bash", re.sub(r"(?<!\S)-f(?!\S)", "--force", normalise_tool(":" + c)[1]))
                 for c in enforce.named_commands(rec)}
    return ({normalise_path(p) for p in applies["paths"] if p.strip()}, tools,
            subject_words(rec["what"] + " " + " ".join(applies["tasks"])))


def same_subject_score(a, b):
    """0 when a and b are about different things; above 0 (up to about 1) when they are about the same thing."""
    paths_a, tools_a, words_a = subject(a)
    paths_b, tools_b, words_b = subject(b)
    commands_a = {t for t in tools_a if t[1]}
    commands_b = {t for t in tools_b if t[1]}
    if commands_a & commands_b:
        return 1.0  # the very same command
    related = any(tool_a == tool_b and (cmd_a.startswith(cmd_b) or cmd_b.startswith(cmd_a))
                  for tool_a, cmd_a in commands_a for tool_b, cmd_b in commands_b)
    if commands_a and commands_b and not related:
        return 0.0  # rules about different commands
    if bool(commands_a) != bool(commands_b) and "failure" in (a.get("kind"), b.get("kind")):
        return 0.0  # what a command taught (`pnpm test`, not `npm test`) stands beside the person's decision
    if not related and _different_commands(a["what"], b["what"]):
        return 0.0  # "never run `pnpm db:push`" / "always run `pnpm check:links`": two commands of one program
    if not commands_a and not commands_b and (not (paths_a or paths_b) or paths_a & paths_b) \
            and choice_relation(a["what"], b["what"]):
        return 0.9  # "use yarn" / "use pnpm": the same choice made again (a failure about a command stays apart)
    if related:
        threshold = 0.5  # "git push --force" and "git push --force origin feature/*": same if the topic agrees
    elif paths_a or paths_b:
        if not paths_a & paths_b:
            return 0.0
        threshold = 0.5
    else:
        threshold = 0.6
    swap = _one_word_swap(a["what"], b["what"], words_a, words_b)
    if swap:
        # One word swapped for another. A value swapped is the same subject said again: "Use 2 spaces" -> "Use 4
        # spaces", "always" -> "never", npm -> pnpm, "use X" -> "use Y". Any other word names another thing:
        # "never edit migrations" and "never edit vendor", folder-1 and folder-2, the home page and the about
        # page are records that hold side by side.
        return 0.5 if _swap_is_a_value(*swap) else 0.0
    shared = words_a & words_b
    smaller = min(len(words_a), len(words_b))
    if not shared or smaller == 0:
        return 0.0
    score = len(shared) / smaller
    if score < threshold or (len(shared) < 2 and smaller > 2):
        return 0.0
    return score


def find_all_same_subject(candidate, records):
    """Every active record about the same thing as candidate, closest first."""
    scored = [(same_subject_score(candidate, r), r["id"], r) for r in records
              if r["status"] == "active" and r["id"] != candidate.get("id")]
    return [r for score, _, r in sorted(scored, key=lambda t: (-t[0], t[1])) if score > 0]


def find_same_subject(root, candidate, records=None):
    """The active record that is about the same thing as candidate (same path, command or topic words), or None.
    When several match, the closest one."""
    if records is None:
        records = load_records(root)
    best, best_score = None, 0.0
    for rec in records:
        if rec["status"] != "active" or rec["id"] == candidate.get("id"):
            continue
        score = same_subject_score(candidate, rec)
        if score > best_score:
            best, best_score = rec, score
    return best
