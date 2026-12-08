"""Learn from what went wrong: a Bash command that failed, then a different form of it that worked.

A failing command is kept as a pending failure in .claude/memory/.pending/ (scrubbed). When a later command about
the same subject succeeds (same script or subcommand word, different form, e.g. "npm test" then "pnpm test"), a
failure record is written: "Use `pnpm test`, not `npm test`", why = the error, source.who = tool-output, scoped to
the failing command pattern and to the script word as a task, so it comes back before the same mistake.

A failure that says something is missing (a git revision, a package script, a command, a make target, a Python
module: missing) is learned with what is missing in plain words. When no working form follows by the end of the
turn, it is kept anyway ("`git log main` fails here: there is no branch or revision `main` here (branches: trunk)")
if the thing is still missing then (settle); a working form found later replaces that record. A command that would
repeat it while the thing is still missing is denied by the PreToolUse hook (would_fail_again).

Python 3.9+, standard library only.
"""
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import time

import scopes
import store
from scrub import scrub

PENDING_MAX_AGE = 6 * 3600
PENDING_MAX = 20

# Commands whose failure teaches nothing about the project (grep exits 1 when it finds nothing, ls on a missing
# path, network fetches), and shell built-ins that only set up the real command.
_IGNORED = {"ls", "cat", "head", "tail", "grep", "egrep", "fgrep", "rg", "ag", "find", "fd", "test", "[", "[[",
            "which", "type", "command", "diff", "cmp", "wc", "echo", "printf", "true", "false", "pwd", "stat", "file",
            "sleep", "kill", "pkill", "pgrep", "ps", "man", "less", "more", "sort", "uniq", "cut", "tr", "awk", "sed",
            "jq", "curl", "wget", "open", "xargs", "tee", "touch", "mkdir", "rm", "cp", "mv", "chmod", "ln", "date"}
_SETUP = {"cd", "export", "source", ".", "set", "unset", "pushd", "popd", "alias"}
_WRAPPERS = {"sudo", "env", "time", "nice", "nohup", "command"}
_FILLER = {"run", "exec", "run-script", "x", "--", "-c", "-m"}
_ERROR_LINE = re.compile(
    r"error|err!|fatal|failed|failure|not found|no such|denied|traceback|exception|cannot|can't|unable|invalid|"
    r"missing|refused|unknown|must|use |please|requires?|deprecated", re.I)
_STDERR_FAILURE = re.compile(r"(?m)^(?:npm ERR!|fatal:|.*: command not found|Traceback \(most recent call last\):)")


# ---------------------------------------------------------------------------------------------------------------
# Commands


def _words(part):
    try:
        words = shlex.split(part, posix=True)
    except ValueError:
        words = part.split()
    while words and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]) or words[0] in _WRAPPERS):
        words = words[1:]
    return [w for w in words if not re.match(r"^\d*[<>]", w)]  # drop redirections like 2>&1, >out.txt


_FILTERS = {"tail", "head", "grep", "egrep", "rg", "less", "more", "cat", "tee", "sort", "uniq", "wc", "cut",
            "sed", "awk", "column", "fold", "nl"}
_OUTPUT_FAILURE = re.compile(
    r"(?m)^\s*(?:npm ERR!|ERR_PNPM|ELIFECYCLE|Error:|error:|ERROR\b|fatal:|FAIL\b|FAILED\b|Traceback \(most recent"
    r"|.*: command not found|.*\bCommand failed\b|.*\bexited with (?:code|status) [1-9])")


def masked_by_filter(command):
    """True for "npm test 2>&1 | tail -40": a pipeline into output filters, whose exit status is the filter's, so
    whether the command failed has to be read from its output."""
    if not isinstance(command, str):
        return False
    pieces = re.split(r"(?<!\|)\|(?!\|)", command)
    if len(pieces) < 2:
        return False
    for piece in pieces[1:]:
        words = _words(piece.strip())
        if not words or os.path.basename(words[0]) not in _FILTERS:
            return False
    return True


# The labels of an exit code, in English and in Serbian (Latin, Cyrillic), German, Spanish and French: "exit code",
# "kod", "излазни код", "Rückgabewert", "código de salida", "code de sortie", and "$?" or "?" alone ("$?=1").
_EXIT_LABEL = (r"exit(?:[\s-]*(?:code|status))?|rc|ret(?:urn)?[\s-]*code|(?:izlazni\s+)?kod|(?:излазни\s+)?код|"
               r"r(?:ü|ue)ckgabewert|c[óo]digo(?:\s+de\s+salida)?|code\s+de\s+sortie|\$\?|\?")
# An exit code the command printed itself, as the last line of its output: "EXIT: 1", "exit code: 127",
# "BUILD EXIT=2", "exit status 1" (./build.sh; echo "EXIT: $?"), "kod: 1", "Exit-Code: 2".
# "status" alone is no exit code: "HTTP status 200" (curl -w), "deploy status 3". Only "exit status" is, and
# "status" / "statut" when the command asked for $? (_PRINTED_CODES).
_PRINTED_EXIT = re.compile(r"^\s*(?:[\w-]+\s+)?(?:%s)\s*[:=]?\s*(\d+)\s*$" % _EXIT_LABEL, re.I)
# A bare number, or numbers, printed by a command that asked for $? or PIPESTATUS (echo "${PIPESTATUS[@]}"), after
# one label word in any script, or one of the labels above: "2", "code=2", "status 1" (echo status $?),
# "statut: 1", "код: 1", "código de salida: 1". Two words that are no label ("HTTP status 200") are none.
_PRINTED_CODES = re.compile(r"^\s*(?:(?:%s|[^\W\d][\w'-]*)(?:\s*[:=]\s*|\s+))?(\d+(?:\s+\d+)*)\s*$" % _EXIT_LABEL,
                            re.I)


def _plugin_command(command):
    """True for the plugin's own remember.py and tidy.py commands: what they print is no exit code of the project."""
    scripts = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
    roots = {scripts, os.path.join(os.environ.get("CLAUDE_PLUGIN_ROOT", "") or scripts, "scripts")}
    return any(os.path.join(r, name) in command for r in roots for name in ("remember.py", "tidy.py"))


def printed_exit_code(stdout, command):
    """True when the output ends with a non-zero exit code the command printed itself."""
    if not isinstance(command, str) or _plugin_command(command):
        return False
    lines = [l for l in (stdout or "").splitlines() if l.strip()]
    if not lines:
        return False
    last = lines[-1]
    m = _PRINTED_EXIT.match(last)
    if m:
        return int(m.group(1)) != 0
    if "$?" in command or "PIPESTATUS" in command:
        m = _PRINTED_CODES.match(last)
        if m:
            return any(int(code) != 0 for code in m.group(1).split())
    return False


def failed_in_output(tool_response, command=None):
    """For a command Claude Code reported as successful: unmistakable failure lines in its stderr, a non-zero exit
    code it printed itself at the end of its output (printed_exit_code), or, when the command was piped into an
    output filter, failure lines in its output."""
    response = tool_response or {}
    if _STDERR_FAILURE.search(response.get("stderr") or ""):
        return True
    if printed_exit_code(response.get("stdout"), command):
        return True
    if masked_by_filter(command):
        return bool(_OUTPUT_FAILURE.search((response.get("stdout") or "") + "\n" + (response.get("stderr") or "")))
    return False


# The programs that print each kind of not-found error; a command is its own program.
_KIND_PROGRAMS = {"revision": ("git",), "pathspec": ("git",), "script": ("npm", "pnpm", "yarn", "bun"),
                  "make target": ("make", "gmake"), "module": ("python", "python3", "pip", "pip3", "uv")}


def missing_in_chain(root, tool_response, command):
    """For a chain Claude Code reported as a success: (the part, the output) when a part that the chain went on
    after (; || or a new line) printed a not-found error about a thing that part names, from a program that prints
    such errors, and the thing is checked to be missing now ("git log main -3 2>&1; git branch -a"). None otherwise:
    a command that only shows such text (cat, grep, echo) or names nothing missing is no failure."""
    if not isinstance(command, str) or _plugin_command(command):
        return None
    response = tool_response or {}
    output = (response.get("stderr") or "") + "\n" + (response.get("stdout") or "")
    found = missing(output.splitlines())
    if found is None:
        return None
    kind, name = found
    pieces = _split_chain(command)
    for i, (piece, _) in enumerate(pieces[:-1]):
        if pieces[i + 1][1] not in (";", "\n", "||"):
            continue
        words = _words(piece)
        if not words:
            continue
        program = os.path.basename(words[0])
        fits = program == name if kind == "command" else program in _KIND_PROGRAMS.get(kind, ())
        if fits and (kind == "command" or name in words[1:]):
            if exists_now(root, found) is False:
                return piece.strip(), output
            return None
    return None


def main_part(command):
    """The simple command that matters in a chain: the first one that isn't cd/export/... ("cd app && npm test"
    -> "npm test"; "npm test 2>&1 | tail" -> "npm test"). None for any other pipeline (its exit status is the
    last command's) or when there is nothing to learn from."""
    if not isinstance(command, str):
        return None
    if masked_by_filter(command):
        command = re.split(r"(?<!\|)\|(?!\|)", command)[0]
    elif "|" in command.replace("||", ""):
        return None
    for part in [p for p, _ in _split_chain(command)] or [command]:  # split outside quotes only
        words = _words(part)
        if not words:
            continue
        program = os.path.basename(words[0])
        if program in _SETUP:
            continue
        if program in _IGNORED:
            return None
        return words
    return None


def describe_command(command):
    """{"text", "pattern", "program", "subjects"} for a command worth learning from, else None. subjects are the
    script or subcommand words and script file names that say what the command is about."""
    words = main_part(command)
    if not words:
        return None
    program = os.path.basename(words[0])
    subjects = set()
    for w in words[1:]:
        if w in _FILLER or w.startswith("-"):
            continue
        base = os.path.basename(w.rstrip("/"))
        if not base or "=" in base:
            continue
        subjects.add(base.lower())
        stem = os.path.splitext(base)[0].lower()
        if stem and stem != base.lower():
            subjects.add(stem)
        if len(subjects) >= 4:
            break
    if "/" in words[0] or words[0].endswith((".sh", ".py", ".js")):  # ./build.sh: the script is the subject
        subjects.add(program.lower())
        subjects.add(os.path.splitext(program)[0].lower())
    # The program, its subcommand and the words the command is about, options passed over: "git log -3
    # --format=%h main" is "git log main" (scopes' matcher passes over options too).
    pattern = [words[0]]
    for w in words[1:]:
        if len(pattern) == 3 or w == "--":
            break
        if w.startswith("-") or w.isdigit() or "%" in w or " " in w:
            continue
        if "/" in w or "=" in w:
            break
        pattern.append(w)
    return {"text": " ".join(words), "pattern": " ".join(pattern), "program": program, "subjects": subjects}


def _split_chain(command):
    """[(piece, operator before it)] for the pieces of a command joined by ; & && || or a newline, outside quotes.
    A pipe stays inside its piece, and so does & in a redirection (2>&1, &> log)."""
    pieces, buf, op, quote, i, n = [], [], "", None, 0, len(command)
    while i < n:
        c = command[i]
        if quote:
            buf.append(c)
            if c == "\\" and quote == '"' and i + 1 < n:
                buf.append(command[i + 1])
                i += 1
            elif c == quote:
                quote = None
            i += 1
            continue
        if c in "'\"":
            quote = c
        elif c == "\\" and i + 1 < n:
            buf.append(command[i:i + 2])
            i += 2
            continue
        elif command.startswith(("&&", "||"), i):
            pieces.append(("".join(buf).strip(), op))
            buf, op = [], command[i:i + 2]
            i += 2
            continue
        elif c in ";\n" or (c == "&" and not (buf and buf[-1] in "<>") and command[i + 1:i + 2] != ">"):
            pieces.append(("".join(buf).strip(), op))
            buf, op = [], ";"
            i += 1
            continue
        buf.append(c)
        i += 1
    pieces.append(("".join(buf).strip(), op))
    return [(p, o) for p, o in pieces if p]


def worked_parts(command):
    """The simple commands that a Bash call Claude Code reported as successful shows to have worked: every part of
    an && chain, but after a ; only the last part ("a; b" exits with b's status, so a may have failed), and none of
    a chain with || (either side may be the one that ran). A here-document is taken whole."""
    if not isinstance(command, str) or not command.strip():
        return []
    if "<<" in command:
        return [command.strip()]
    pieces = _split_chain(command)
    last = max((i for i, (_, op) in enumerate(pieces) if op == ";"), default=0)
    tail = pieces[last:]
    if any(op == "||" for _, op in tail[1:]):
        return []
    return [p for p, _ in tail]


def subject_key(word):
    """A subject word without its separators and case: check-links, check:links, check_links and checkLinks are
    one script."""
    return re.sub(r"[:_-]", "", word.lower())


def same_subject(failed, worked):
    """A different form of the same thing: they share a script/subcommand word (whatever its separators: "pnpm run
    check-links" and "pnpm check:links") and are not the same command."""
    if failed["text"] == worked["text"]:
        return False
    keys = {subject_key(s) for s in failed["subjects"]} - {""}
    return bool(keys & {subject_key(s) for s in worked["subjects"]})


def error_lines(output, limit=2):
    """The first lines of an error that say what went wrong (not npm's "> app@1.0.0 test" banner)."""
    lines = [l.strip() for l in (output or "").splitlines()]
    lines = [l for l in lines if l and not re.match(r"^Exit code \d+$", l) and not l.startswith(">")]
    picked = [l for l in lines if _ERROR_LINE.search(l)][:limit] or lines[:limit]
    return [store._one_line(scrub(l), 200) for l in picked]


# ---------------------------------------------------------------------------------------------------------------
# What a failure says is missing

_Q = r"""['"`‘’]?"""
_MISSING = (
    ("revision", re.compile(r"ambiguous argument '([^']+)': unknown revision")),
    ("revision", re.compile(r"\bbad revision '([^']+)'")),
    ("revision", re.compile(r"\binvalid reference: (\S+)")),
    ("pathspec", re.compile(r"\bpathspec '([^']+)' did not match any file\(s\) known to git")),
    ("revision", re.compile(r"\bcouldn't find remote ref (\S+)")),
    ("script", re.compile(r"\bMissing script:? %s([\w:.@/-]+)" % _Q)),
    ("script", re.compile(r'\bCommand "([^"]+)" not found')),
    ("command", re.compile(r"\bcommand not found: ([\w.+-]+)")),
    ("command", re.compile(r"(?:^|\s)([\w.+-]+): command not found")),
    ("make target", re.compile(r"No rule to make target %s([^'’`\s]+?)%s[.,]" % (_Q, _Q))),
    ("module", re.compile(r"No module named %s([\w.]+)" % _Q)),
)
_MISSING_WORDS = {"revision": "there is no branch or revision `%s` here",
                  "pathspec": "git knows no branch or file `%s` here", "script": "there is no package script `%s` here",
                  "command": "there is no command `%s` here", "make target": "there is no make target `%s` here",
                  "module": "there is no Python module `%s` here"}


def missing(error_lines):
    """(kind, name) for an error that says something does not exist: ("revision", "main") from git's "unknown
    revision", ("script", "lint"), ("command", "pnpx"), ("make target", "deploy"), ("module", "requests"). None
    for any other failure: a failing test or a build error names nothing missing."""
    for line in error_lines or ():
        for kind, pattern in _MISSING:
            m = pattern.search(line or "")
            if m:
                return kind, m.group(1).strip("'\"`‘’")
    return None


def missing_words(found):
    return _MISSING_WORDS[found[0]] % found[1]


def _git(root, *args):
    try:
        proc = subprocess.run(["git"] + list(args), cwd=root, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc


def _package_scripts(root):
    try:
        with open(os.path.join(root, "package.json"), encoding="utf-8") as f:
            scripts = json.load(f).get("scripts")
    except (OSError, ValueError, AttributeError):
        return None
    return list(scripts) if isinstance(scripts, dict) else None


def exists_now(root, found):
    """True when what the failure said was missing is there now, False when it is still missing, None when the
    plugin cannot tell (a Python module, a folder that is no git repository)."""
    kind, name = found
    if kind in ("revision", "pathspec"):
        proc = _git(root, "rev-parse", "--verify", "--quiet", name + "^{commit}")
        if proc is None or _git(root, "rev-parse", "--git-dir").returncode != 0:
            return None
        if proc.returncode == 0:
            return True
        return os.path.exists(os.path.join(root, name)) if kind == "pathspec" else False
    if kind == "script":
        scripts = _package_scripts(root)
        return None if scripts is None else name in scripts
    if kind == "command":
        return shutil.which(name) is not None
    if kind == "make target":
        try:
            with open(os.path.join(root, "Makefile"), encoding="utf-8") as f:
                text = f.read()
        except OSError:
            return None
        return bool(re.search(r"(?m)^%s\s*:" % re.escape(name), text))
    return None


def what_exists(root, found):
    """The things of that kind that do exist, for the record: "branches: trunk", "scripts: check:links, test"."""
    kind = found[0]
    if kind in ("revision", "pathspec"):
        proc = _git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads")
        names = proc.stdout.split() if proc is not None and proc.returncode == 0 else []
        label = "branches"
    elif kind == "script":
        names, label = _package_scripts(root) or [], "scripts"
    else:
        return ""
    if not names:
        return ""
    shown = ", ".join(names[:8]) + (", …" if len(names) > 8 else "")
    return "%s: %s" % (label, shown)


def _missing_said(root, found):
    there = what_exists(root, found)
    return missing_words(found) + (" (%s)" % there if there else "")


# ---------------------------------------------------------------------------------------------------------------
# Pending failures


def pending_dir(root):
    return os.path.join(store.memory_dir(root), ".pending")


def _now():
    return time.time()


def load_pending(root):
    folder = pending_dir(root)
    items = []
    if not os.path.isdir(folder):
        return items
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            with open(path, encoding="utf-8") as f:
                item = json.load(f)
        except (OSError, ValueError):
            continue
        if _now() - item.get("at", 0) > PENDING_MAX_AGE:
            os.unlink(path)
            continue
        item["_path"] = path
        items.append(item)
    items.sort(key=lambda i: i.get("at", 0))
    return items


def save_pending(root, command, error, session_id):
    info = describe_command(command)
    if info is None:
        return None
    store.ensure_store(root)
    lines = error_lines(error)
    item = {"command": scrub(info["text"]), "pattern": scrub(info["pattern"]), "error": lines,
            "subjects": sorted(info["subjects"]), "when": store.now_utc(), "at": _now(), "session": session_id or ""}
    name = hashlib.sha1(info["text"].encode("utf-8")).hexdigest()[:12] + ".json"
    store._write_text(os.path.join(pending_dir(root), name), json.dumps(item, ensure_ascii=False, indent=1) + "\n")
    for old in load_pending(root)[:-PENDING_MAX]:
        os.unlink(old["_path"])
    return item


def _save_item(item):
    data = {k: v for k, v in item.items() if not k.startswith("_")}
    store._write_text(item["_path"], json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def clear_pending(item):
    try:
        os.unlink(item["_path"])
    except OSError:
        pass


# ---------------------------------------------------------------------------------------------------------------
# Learning


def _pattern(item, found):
    """The failing command's pattern, with the missing thing added when the pattern stopped before it: "git
    checkout -- src/typo.ts" is "git checkout src/typo.ts", not every checkout."""
    pattern = item["pattern"]
    if found and found[1] not in pattern.split():
        pattern += " " + found[1]
    return pattern


def failure_record(item, worked, session_id):
    error = "; ".join(item["error"]) or "it failed"
    tasks = [s for s in item["subjects"] if "." not in s and len(s) >= 3][:2]
    found = missing(item["error"])
    what = "Use `%s`, not `%s`" % (worked["text"], item["command"])
    if found:
        what += ": " + missing_words(found)
    return store.new_record(
        "failure", what, why=error, who="tool-output",
        said="`%s` failed: %s" % (item["command"], " / ".join(item["error"])), session=session_id or "",
        tools=["Bash:%s*" % _pattern(item, found)], tasks=tasks)


def unresolved_record(root, item, found):
    """The record for a not-found failure no working form followed: what fails and what is missing."""
    tasks = [s for s in item["subjects"] if "." not in s and len(s) >= 3][:2]
    pattern = _pattern(item, found)
    return store.new_record(
        "failure", "`%s` fails here: %s" % (pattern, _missing_said(root, found)),
        why="; ".join(item["error"]) or "it failed", who="tool-output",
        said="`%s` failed: %s" % (item["command"], " / ".join(item["error"])), session=item.get("session") or "",
        tools=["Bash:%s*" % pattern], tasks=tasks)


def settle(root, session_id=None):
    """At the end of a turn (session_id: that session's failures) or at session start (None: every one left):
    a pending failure that says something is missing, with no working form after it, becomes a failure record
    while the thing is still missing. The pending item stays, marked, so that a working form found later replaces
    the record. Returns the records written."""
    written = []
    for item in load_pending(root):
        if item.get("settled_as") or (session_id is not None and item.get("session") != session_id):
            continue
        found = missing(item.get("error"))
        if found is None:
            continue
        if exists_now(root, found):
            clear_pending(item)  # it is there now: nothing to keep
            continue
        if any(r["applies"]["tools"] and scopes.tool_matches(r, "Bash", {"command": item["command"]}, [])
               for r in store.load_records(root, status="active")):
            clear_pending(item)  # a record already covers it
            continue
        rec, _ = store.add_record(root, unresolved_record(root, item, found))
        item["settled_as"] = rec["id"]
        _save_item(item)
        written.append(rec)
    return written


# What a repeat is denied for: things checked in the project itself. A command that was not found is only reminded:
# the hook's PATH can differ from the one Claude's shell has (nvm, a shell rc file), so "missing" could be wrong.
DENY_KINDS = ("revision", "pathspec", "script", "make target")


def would_fail_again(root, command):
    """(record, the missing thing said with what exists) for an active failure record this Bash command repeats,
    when the record says something is missing (DENY_KINDS), the command names it, and it is checked to be missing
    still. None otherwise: a failure that names nothing missing, or one that cannot be checked, never stops a
    command."""
    if not isinstance(command, str):
        return None
    try:
        words = set(shlex.split(command))
    except ValueError:
        words = set(command.split())
    for rec in store.load_records(root, status="active"):
        if rec["kind"] != "failure" or not rec["applies"]["tools"]:
            continue
        if not scopes.tool_matches(rec, "Bash", {"command": command}, []):
            continue
        found = missing([rec["why"], rec["source"]["said"]])
        if found is None or found[0] not in DENY_KINDS or found[1] not in words or exists_now(root, found) is not False:
            continue
        return rec, _missing_said(root, found)
    return None


def learn_from_success(root, command, session_id):
    """After a command succeeded: turn a pending failure about the same subject into a failure record.
    Returns the records written."""
    # Each part that worked, so that "git branch -a && git log trunk -3" teaches what "git log main -3" should have
    # been, not only its first part.
    worked_list = [w for w in (describe_command(p) for p in worked_parts(command)) if w]
    if not worked_list:
        return []
    written = []
    for item in load_pending(root):
        failed = {"text": item["command"], "subjects": set(item.get("subjects") or [])}
        if any(failed["text"] == w["text"] for w in worked_list):
            clear_pending(item)  # the same command worked this time: nothing new to learn
            continue
        worked = next((w for w in worked_list if same_subject(failed, w)), None)
        if worked is None:
            continue
        rec = failure_record(item, worked, session_id)
        settled = item.get("settled_as")  # kept at the end of a turn with no working form: this one replaces it
        active = [r for r in store.load_records(root, status="active") if r["id"] != settled]
        known = any(r["what"] == rec["what"] or (r["applies"]["tools"] and scopes.tool_matches(
            r, "Bash", {"command": item["command"]}, [])) for r in active)
        if not known:  # Claude may already have saved what it learned, with more context than we have
            still = settled and store.get_record(root, settled)
            rec, _ = store.add_record(root, rec, supersedes=settled if still and still["status"] == "active" else None)
            written.append(rec)
        clear_pending(item)
    return written
