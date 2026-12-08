"""Learn from what went wrong: a Bash command that failed, then a different form of it that worked.

A failing command is kept as a pending failure in .claude/memory/.pending/ (scrubbed). When a later command about
the same subject succeeds (same script or subcommand word, different form, e.g. "npm test" then "pnpm test"), a
failure record is written: "Use `pnpm test`, not `npm test`", why = the error, source.who = tool-output, scoped to
the failing command pattern and to the script word as a task, so it comes back before the same mistake.

Python 3.9+, standard library only.
"""
import hashlib
import json
import os
import re
import shlex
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
    pattern = []
    for w in words[:3]:
        if pattern and (w == "--" or "/" in w or "=" in w):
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


def clear_pending(item):
    try:
        os.unlink(item["_path"])
    except OSError:
        pass


# ---------------------------------------------------------------------------------------------------------------
# Learning


def failure_record(item, worked, session_id):
    error = "; ".join(item["error"]) or "it failed"
    tasks = [s for s in item["subjects"] if "." not in s and len(s) >= 3][:2]
    return store.new_record(
        "failure", "Use `%s`, not `%s`" % (worked["text"], item["command"]), why=error, who="tool-output",
        said="`%s` failed: %s" % (item["command"], " / ".join(item["error"])), session=session_id or "",
        tools=["Bash:%s*" % item["pattern"]], tasks=tasks)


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
        active = store.load_records(root, status="active")
        known = any(r["what"] == rec["what"] or (r["applies"]["tools"] and scopes.tool_matches(
            r, "Bash", {"command": item["command"]}, [])) for r in active)
        if not known:  # Claude may already have saved what it learned, with more context than we have
            rec, _ = store.add_record(root, rec)
            written.append(rec)
        clear_pending(item)
    return written
