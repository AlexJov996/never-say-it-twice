"""Where a record applies: path globs, tool patterns and task words, and once-per-session delivery.

A record is scoped when any of applies.paths, applies.tasks or applies.tools is set. A scoped record is shown only
when a tool touches a matching path or runs a matching command, or when a prompt names one of its tasks, and only
once per session. Records with no scope at all are project-wide: SessionStart shows those.

Python 3.9+, standard library only.
"""
import os
import re
import fnmatch
import shlex

import store

_GLOB_CACHE = {}


def is_scoped(rec):
    a = rec["applies"]
    return bool(a["paths"] or a["tasks"] or a["tools"])


# ---------------------------------------------------------------------------------------------------------------
# Paths


def _glob_regex(pattern):
    """gitignore-style: * stays inside one folder, ** crosses folders, ? is one character, [...] a set."""
    if pattern in _GLOB_CACHE:
        return _GLOB_CACHE[pattern]
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c == "[":
            end = pattern.find("]", i + 1)
            if end == -1:
                out.append(re.escape(c))
                i += 1
            else:
                body = pattern[i + 1:end]
                out.append("[" + ("^" + body[1:] if body.startswith("!") else body) + "]")
                i = end + 1
        else:
            out.append(re.escape(c))
            i += 1
    regex = re.compile("^" + "".join(out) + "$")
    _GLOB_CACHE[pattern] = regex
    return regex


def _clean(path):
    path = (path or "").strip().replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path


def glob_match(pattern, path):
    """True when path (relative to the project, with /) matches pattern. A pattern with no / matches the file or
    folder name anywhere (like .gitignore); a pattern with no wildcard also matches everything under that folder."""
    pattern, path = _clean(pattern).lstrip("/").rstrip("/"), _clean(path)
    if not pattern or not path:
        return False
    regex = _glob_regex(pattern)
    if regex.match(path):
        return True
    if "/" not in pattern and any(regex.match(part) for part in path.split("/")):
        return True
    if not any(ch in pattern for ch in "*?["):
        return path.startswith(pattern.rstrip("/") + "/")
    return False


def relative_path(path, root, cwd=None):
    """path relative to the project root, with /, or None when it is outside the project."""
    if not isinstance(path, str) or not path.strip():
        return None
    full = path if os.path.isabs(path) else os.path.join(cwd or root, path)
    full = os.path.realpath(full)
    base = os.path.realpath(root)
    if full != base and not full.startswith(base + os.sep):
        return None
    rel = os.path.relpath(full, base).replace(os.sep, "/")
    return None if rel == "." else rel


def paths_match(rec, rel_paths):
    return [p for p in rel_paths if any(glob_match(g, p) for g in rec["applies"]["paths"])]


# ---------------------------------------------------------------------------------------------------------------
# Tools and commands


_SEPARATORS = re.compile(r"\s*(?:&&|\|\||;|\||\n)\s*")
_ENV_PREFIX = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)+")


def command_parts(command):
    """The command and each simple command chained in it, without leading VAR=value assignments."""
    parts = [command.strip()]
    for piece in _SEPARATORS.split(command or ""):
        piece = _ENV_PREFIX.sub("", piece.strip())
        if piece and piece not in parts:
            parts.append(piece)
    return parts


_WRAPPERS = {"sudo", "command", "env", "time", "nohup", "exec", "nice", "builtin"}
_OPERATORS = {";", "&&", "||", "|", "&", "|&", ";;", "(", ")", "\n"}


def simple_commands(command, depth=0):
    """The simple commands of a shell command line, each as a list of words, read the way the shell reads them:
    quotes respected, so text inside a quoted argument is never taken for a command of its own. Leading VAR=value
    assignments and wrappers (sudo, env, time, nohup...) are dropped, and `bash -c "..."` is looked inside.
    None when the line can't be parsed (unbalanced quotes): such a line matches nothing."""
    if not isinstance(command, str) or depth > 2:
        return None
    try:
        lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
        lexer.whitespace_split = True
        lexer.commenters = "#"  # as in bash: a word starting with # starts a comment
        tokens = list(lexer)
    except ValueError:
        return None
    out, words = [], []
    for token in tokens + [";"]:
        if token in _OPERATORS or (token and set(token) <= set(";&|()")):
            while words and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]) or words[0] in _WRAPPERS):
                words = words[1:]
            if len(words) >= 3 and os.path.basename(words[0]) in ("bash", "sh", "zsh", "dash") and words[1] == "-c":
                inner = simple_commands(words[2], depth + 1)
                if inner:
                    out.extend(inner)
            elif words:
                out.append(words)
            words = []
        else:
            words.append(token)
    return out


def _command_match(pattern, command):
    """Deterministic match of a pattern like "git push --force*" against a command line. The pattern's leading
    words (the program and its subcommands, up to the first one starting with "-") must be the command's first
    words, in place (the program also by its base name: /usr/bin/git is git); every later pattern word must
    come after them, in order. Each word is a glob ("--force*" also takes --force-with-lease). So
    "git push origin main --force" matches, and "git push origin main", "git commit -m 'git push --force'" and
    "echo git push --force" do not. A pattern that is only "*" matches every command."""
    pattern_words = pattern.split()
    if pattern_words and pattern_words[-1] == "*":
        pattern_words = pattern_words[:-1]
    if not pattern_words:
        return True
    lead = []
    for word in pattern_words:
        if word.startswith("-"):
            break
        lead.append(word)
    rest = pattern_words[len(lead):]
    for words in simple_commands(command) or []:
        if len(words) < len(lead):
            continue
        ok = True
        for i, p in enumerate(lead):
            word = words[i]
            if not (fnmatch.fnmatchcase(word, p) or (i == 0 and "/" not in p
                                                       and fnmatch.fnmatchcase(os.path.basename(word), p))):
                ok = False
                break
        if not ok:
            continue
        position = len(lead)
        for p in rest:
            while position < len(words) and not fnmatch.fnmatchcase(words[position], p):
                position += 1
            if position == len(words):
                ok = False
                break
            position += 1
        if ok:
            return True
    return False


def tool_matches(rec, tool_name, tool_input, rel_paths):
    """True when one of the record's applies.tools patterns matches this tool call. "Edit" names a tool;
    "Bash:psql*" a tool and a command; "Edit:src/api/**" a tool and a path."""
    for pattern in rec["applies"]["tools"]:
        name, sep, rest = pattern.partition(":")
        if name.strip().lower() not in ("*", (tool_name or "").lower()):
            continue
        if not sep or not rest.strip() or rest.strip() == "*":
            return True
        command = (tool_input or {}).get("command")
        if isinstance(command, str) and _command_match(rest, command):
            return True
        if any(glob_match(rest.strip(), p) for p in rel_paths):
            return True
    return False


def tool_call_matches(rec, tool_name, tool_input, rel_paths):
    """(True, matching paths) when this tool call is a moment the record is for. With only applies.paths, a
    matching path is enough; with only applies.tools, a matching tool pattern. With both, both must match:
    paths ["dist/**"] and tools ["Edit", "Write"] means editing in dist/, not every edit anywhere."""
    a = rec["applies"]
    hits = paths_match(rec, rel_paths) if a["paths"] else []
    if a["paths"] and a["tools"]:
        return bool(hits) and tool_matches(rec, tool_name, tool_input, rel_paths), hits
    if a["paths"]:
        return bool(hits), hits
    if a["tools"]:
        return tool_matches(rec, tool_name, tool_input, rel_paths), hits
    return False, hits


def paths_in_tool_input(tool_name, tool_input, root, cwd=None):
    """Project-relative paths a tool call touches: file_path / path / notebook_path, or path-like words of a Bash
    command."""
    tool_input = tool_input or {}
    found = []
    for key in ("file_path", "path", "notebook_path"):
        rel = relative_path(tool_input.get(key), root, cwd)
        if rel:
            found.append(rel)
    command = tool_input.get("command")
    if tool_name == "Bash" and isinstance(command, str):
        try:
            words = shlex.split(command, posix=True)
        except ValueError:
            words = command.split()
        for word in words:
            if word.startswith("-") or "=" in word or ("/" not in word and "." not in word):
                continue
            rel = relative_path(word, root, cwd)
            if rel and rel not in found:
                found.append(rel)
    return found


# ---------------------------------------------------------------------------------------------------------------
# Tasks


def task_matches(rec, prompt):
    """True when the prompt names one of the record's task words: whole words, and for words of four letters or
    more any word that starts with them ("deploy" matches "deploying")."""
    text = (prompt or "").lower()
    for task in rec["applies"]["tasks"]:
        task = " ".join(task.lower().split())
        if not task:
            continue
        tail = r"\w*" if len(task) >= 4 else r"\b"
        if re.search(r"(?<![a-z0-9_])" + re.escape(task) + tail, text):
            return True
    return False


# ---------------------------------------------------------------------------------------------------------------
# Once per session


def _marker(root, session_id):
    safe = re.sub(r"[^A-Za-z0-9-]", "", session_id or "")[:80] or "no-session"
    return os.path.join(store.memory_dir(root), ".delivered", safe)


def delivered(root, session_id):
    try:
        with open(_marker(root, session_id), encoding="utf-8") as f:
            return {line.strip() for line in f if line.strip()}
    except OSError:
        return set()


def mark_delivered(root, session_id, ids):
    if not ids:
        return
    path = _marker(root, session_id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    store.ensure_gitignore(root)
    with open(path, "a", encoding="utf-8") as f:
        f.write("".join(i + "\n" for i in ids))


def forget_delivered(root, session_id):
    """After the context is compacted or cleared, scoped records may be needed again."""
    try:
        os.unlink(_marker(root, session_id))
    except OSError:
        pass


def take_undelivered(root, session_id, records):
    """The records not yet shown this session, marked as shown now."""
    seen = delivered(root, session_id)
    fresh = [r for r in records if r["id"] not in seen]
    mark_delivered(root, session_id, [r["id"] for r in fresh])
    return fresh
