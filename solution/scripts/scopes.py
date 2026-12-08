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
    folder name anywhere (like .gitignore); a pattern with no wildcard also matches everything under that folder.
    A pattern ending in "/**" also matches the folder itself: "rm -rf src/generated" touches all of
    src/generated/**."""
    pattern, path = _clean(pattern).lstrip("/").rstrip("/"), _clean(path)
    if not pattern or not path:
        return False
    regex = _glob_regex(pattern)
    if regex.match(path):
        return True
    if pattern.endswith("/**") and _glob_regex(pattern[:-3]).match(path.rstrip("/")):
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


_WRAPPERS = {"sudo", "doas", "command", "env", "time", "nohup", "exec", "nice", "builtin", "timeout", "stdbuf",
             "xargs"}
_OPERATORS = {";", "&&", "||", "|", "&", "|&", ";;", "(", ")", "\n"}

# The options that take the next word as their value, for wrappers and for programs that take options before their
# subcommand. Any other word starting with "-" is read as an option on its own ("--no-pager", "-C.", "--git-dir=x").
_VALUE_OPTIONS = {
    # wrappers
    "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "-T", "--user", "--group", "--chdir", "--host",
             "--prompt", "--role", "--type", "--other-user", "--close-from", "--command-timeout"},
    "doas": {"-u", "-C"},
    "env": {"-u", "--unset", "-C", "--chdir"},
    "nice": {"-n", "--adjustment"},
    "time": {"-f", "--format", "-o", "--output"},
    "exec": {"-a"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"},
    "stdbuf": {"-i", "-o", "-e", "--input", "--output", "--error"},
    "xargs": {"-I", "-n", "-P", "-L", "-d", "-E", "-s", "-a", "--max-args", "--max-procs", "--max-lines",
              "--delimiter", "--eof", "--max-chars", "--arg-file", "--process-slot-var"},
    # programs: the options they take before (or between) their subcommands
    "git": {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env"},
    "docker": {"-H", "--host", "-c", "--context", "--config", "-l", "--log-level", "--tlscacert", "--tlscert",
               "--tlskey", "-f", "--file", "-p", "--project-name", "--profile", "--env-file", "--project-directory",
               "--ansi", "--progress", "--parallel"},
    "docker-compose": {"-f", "--file", "-p", "--project-name", "--profile", "--env-file", "--project-directory",
                       "-H", "--host", "--context", "--ansi", "--progress", "--parallel"},
    "podman": {"-c", "--connection", "--url", "--root", "--runroot", "--log-level", "--storage-driver"},
    "kubectl": {"-n", "--namespace", "--context", "--kubeconfig", "--cluster", "--user", "-s", "--server",
                "--token", "--as", "--as-group", "--request-timeout", "--cache-dir", "--certificate-authority",
                "--client-certificate", "--client-key", "--tls-server-name", "-v"},
    "helm": {"-n", "--namespace", "--kube-context", "--kubeconfig", "--registry-config", "--repository-config",
             "--repository-cache"},
    "npm": {"-C", "--prefix", "-w", "--workspace", "--userconfig", "--cache", "--registry", "--loglevel"},
    "pnpm": {"-C", "--dir", "-F", "--filter", "--filter-prod", "--workspace-dir", "--reporter", "--loglevel"},
    "yarn": {"--cwd"},
    "bun": {"--cwd", "--config", "-c"},
    "make": {"-C", "--directory", "-f", "--file", "--makefile", "-I", "--include-dir", "-o", "-W"},
    "cargo": {"-C", "--config", "-Z", "--color"},
    "composer": {"-d", "--working-dir"},
    "php": {"-d", "-c", "-z"},
    "systemctl": {"-H", "--host", "-M", "--machine"},
    "aws": {"--profile", "--region", "--output", "--endpoint-url", "--color", "--ca-bundle"},
    "gcloud": {"--project", "--account", "--configuration", "--impersonate-service-account"},
}
_TOOLCHAIN = {"cargo", "rustup"}  # cargo +nightly publish


def past_options(words, position, program):
    """The index of the first word at or after position that is neither an option of program nor such an
    option's value: in "git -C . --no-pager stash", from 1 it goes past "-C ." and "--no-pager" to "stash"."""
    takes = _VALUE_OPTIONS.get(program, ())
    while position < len(words):
        word = words[position]
        if not ((word.startswith("-") and word != "-") or (program in _TOOLCHAIN and word.startswith("+"))):
            break
        position += 1
        if word in takes and position < len(words):
            position += 1
    return position


def _drop_wrappers(words):
    """words without leading VAR=value assignments and wrappers, each with its options ("sudo -u root",
    "env -i", "nice -n 10", "timeout -s KILL 5"), so that the program comes first."""
    while words:
        first = os.path.basename(words[0])
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]
        elif first in _WRAPPERS:
            if first == "command" and len(words) > 1 and words[1] in ("-v", "-V"):
                break  # "command -v git" asks where git is; it doesn't run it
            words = words[past_options(words, 1, first):]
            if first == "timeout" and words:
                words = words[1:]  # the duration
        else:
            break
    return words


def simple_commands(command, depth=0):
    """The simple commands of a shell command line, each as a list of words, read the way the shell reads them:
    quotes respected, so text inside a quoted argument is never taken for a command of its own. Leading VAR=value
    assignments and wrappers (sudo, env, time, nohup, xargs...) are dropped with their options, and
    `bash -c "..."` is looked inside.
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
            words = _drop_wrappers(words)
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
    words, in place (the program also by its base name: /usr/bin/git is git), with only options between them:
    "git -C . stash", "git --no-pager stash" and "git -c core.pager=cat stash" are "git stash" (an option that
    takes a value takes the next word with it, per _VALUE_OPTIONS). Every later pattern word must come after
    them: an option (a word starting with "-") anywhere, any other word in order. Each word is a glob
    ("--force*" also takes --force-with-lease, "-f*" takes -f and -fu). So "git push origin main --force" matches
    "git push --force*" and "git push --force* main", and "git push origin main", "git commit -m 'git push
    --force'", "git log stash" and "echo git push --force" do not. A pattern that is only "*" matches every command."""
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
        ok, position, program = True, 0, os.path.basename(words[0])
        for i, p in enumerate(lead):
            if i:
                position = past_options(words, position, program)
            if position == len(words):
                ok = False
                break
            word = words[position]
            if not (fnmatch.fnmatchcase(word, p) or (i == 0 and "/" not in p
                                                       and fnmatch.fnmatchcase(os.path.basename(word), p))):
                ok = False
                break
            position += 1
        if not ok:
            continue
        after = words[position:]
        if not all(any(fnmatch.fnmatchcase(w, p) for w in after) for p in rest if p.startswith("-")):
            continue
        for p in (p for p in rest if not p.startswith("-")):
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


# What a shell command writes, read by a tokenizer of its own (_shell_tokens) that knows what was quoted: a quoted
# ">" is text (grep ">" f), an unquoted one is a redirection even when glued to the words around it (echo x>>f).
# Programs that change the files they are given, and the options of each that take a value.
_WRITERS = {
    "sed": {"-e", "-f", "-l", "--expression", "--file", "--line-length"},
    "tee": set(), "touch": {"-t", "-d", "-r"}, "truncate": {"-s", "-r", "--size", "--reference"},
    "chmod": set(), "chown": set(), "chgrp": set(), "rm": set(), "rmdir": set(), "unlink": set(),
    "cp": {"-t", "-S", "--target-directory", "--suffix"}, "mv": {"-t", "-S", "--target-directory", "--suffix"},
}


_CONTROL_OPS = ("&&", "||", "|&", ";;", "|", ";", "&", "(", ")")
# Longest first. ">&" and "<&" take a file descriptor ("2>&1", ">&-") or, for ">&", a file (">&both.log").
_REDIRECT_OPS = ("&>>", "&>", ">>", ">|", ">&", "<<<", "<<-", "<<", "<&", "<>", ">", "<")


class _Unbalanced(ValueError):
    pass


def _quoted_word(text, i):
    """Read one shell word from text[i] on, the way the shell does: quotes and backslashes removed, $(...), ${...}
    and backquotes kept whole (what runs inside them is not read). Returns (word, index after it); the word is ""
    for an empty quoted string ('') and None when nothing is there."""
    out, n, found = [], len(text), False
    while i < n:
        c = text[i]
        if c in " \t\n" or c in ";&|()<>":
            break
        found = True
        if c == "\\":
            if i + 1 < n and text[i + 1] != "\n":
                out.append(text[i + 1])
            i += 2
        elif c == "'":
            end = text.find("'", i + 1)
            if end == -1:
                raise _Unbalanced()
            out.append(text[i + 1:end])
            i = end + 1
        elif c == '"':
            i += 1
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n and text[i + 1] in '"\\$`':
                    i += 1
                out.append(text[i])
                i += 1
            if i >= n:
                raise _Unbalanced()
            i += 1
        elif c == "$" and i + 1 < n and text[i + 1] in "({":
            close, depth, j = ")" if text[i + 1] == "(" else "}", 0, i + 1
            while j < n:
                if text[j] == text[i + 1]:
                    depth += 1
                elif text[j] == close:
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            if j >= n:
                raise _Unbalanced()
            out.append(text[i:j + 1])
            i = j + 1
        elif c == "`":
            end = text.find("`", i + 1)
            if end == -1:
                raise _Unbalanced()
            out.append(text[i:end + 1])
            i = end + 1
        else:
            out.append(c)
            i += 1
    return ("".join(out) if found else None), i


def _shell_tokens(command):
    """The tokens of a shell command line: ("word", text), ("op", control operator) or ("redirect", operator,
    target). A here-document's body is skipped, a # comment too. Raises _Unbalanced for an unclosed quote."""
    tokens, heredocs, i, n = [], [], 0, len(command)
    while i < n:
        c = command[i]
        if c in " \t":
            i += 1
        elif c == "\n":
            tokens.append(("op", ";"))
            i += 1
            for delimiter in heredocs:  # the body runs up to the delimiter line
                while i < n:
                    end = command.find("\n", i)
                    line = command[i:] if end == -1 else command[i:end]
                    i = n if end == -1 else end + 1
                    if line.strip() == delimiter:
                        break
            heredocs = []
        elif c == "#":
            end = command.find("\n", i)
            i = n if end == -1 else end
        elif c in "<>" or command.startswith("&>", i):
            op = next(o for o in _REDIRECT_OPS if command.startswith(o, i))
            i += len(op)
            while i < n and command[i] in " \t":
                i += 1
            target, i = _quoted_word(command, i)
            if op in ("<<", "<<-") and target is not None:
                heredocs.append(target)
            tokens.append(("redirect", op, target or ""))
        elif c in ";&|()":
            op = next(o for o in _CONTROL_OPS if command.startswith(o, i))
            tokens.append(("op", op))
            i += len(op)
        else:
            start = i
            word, i = _quoted_word(command, i)
            if i < n and command[i] in "<>" and command[start:i].isdigit():
                # "2>err.log": the digits are the descriptor the redirection is for, not a word
                continue
            tokens.append(("word", word))
    return tokens


def _write_commands(command, depth=0):
    """[(words, redirection targets written)] for each simple command of a shell command line, the words with
    leading assignments and wrappers dropped and `bash -c "..."` looked inside. [] when it can't be read."""
    if not isinstance(command, str) or depth > 2:
        return []
    try:
        tokens = _shell_tokens(command)
    except _Unbalanced:
        return []
    out, words, targets = [], [], []
    for token in tokens + [("op", ";")]:
        if token[0] == "word":
            words.append(token[1])
        elif token[0] == "redirect":
            op, target = token[1], token[2]
            fd = re.fullmatch(r"\d+|-", target or "-")
            if (op.startswith((">", "&>")) or op == "<>") and not (op == ">&" and fd) and target:
                targets.append(target)
        else:
            words = _drop_wrappers(words)
            if len(words) >= 3 and os.path.basename(words[0]) in ("bash", "sh", "zsh", "dash") and words[1] == "-c":
                out.extend(_write_commands(words[2], depth + 1))
                if targets:
                    out.append(([], targets))
            elif words or targets:
                out.append((words, targets))
            words, targets = [], []
    return out


def _operands(words, value_options):
    """The non-option words after the program, skipping the value of each option in value_options."""
    out, i, options_done = [], 1, False
    while i < len(words):
        word = words[i]
        if options_done or word == "-" or not word.startswith("-"):
            out.append(word)
        elif word == "--":
            options_done = True
        elif word in value_options:
            i += 1
        i += 1
    return out


def _option_value(words, short, long):
    """The value of option short ("-t dir") or long ("--target-directory=dir"), or None."""
    for i, word in enumerate(words):
        if word == short and i + 1 < len(words):
            return words[i + 1]
        if word.startswith(long + "="):
            return word[len(long) + 1:]
    return None


def _files_written(words):
    """The file words a simple command (program first) changes, from the program and its arguments."""
    program = os.path.basename(words[0]) if words else ""
    if program == "dd":
        return [w[3:] for w in words[1:] if w.startswith("of=")]
    if program not in _WRITERS:
        return []
    if program == "sed":
        in_place = [i for i, w in enumerate(words) if re.match(r"^-[A-Za-z]*i", w) or w.startswith("--in-place")]
        if not in_place:
            return []
        words = list(words)
        for i in in_place:
            if words[i] == "-i" and i + 1 < len(words) and words[i + 1] == "":
                words[i + 1] = "-"  # BSD sed -i '': the empty backup suffix, not a file
        files = [w for w in _operands(words, _WRITERS["sed"]) if w != "-"]
        has_script = any(w in ("-e", "-f", "--expression", "--file") or w.startswith(("--expression=", "--file="))
                         for w in words)
        return files if has_script else files[1:]
    operands = [w for w in _operands(words, _WRITERS[program]) if w]
    if program in ("chmod", "chown", "chgrp") and not any(w.startswith("--reference") for w in words):
        return operands[1:]  # the mode or owner first
    if program in ("cp", "mv"):
        target = _option_value(words, "-t", "--target-directory")
        if target is not None:
            return [target] + (operands if program == "mv" else [])
        if len(operands) < 2:
            return []
        return operands if program == "mv" else operands[-1:]  # mv also takes the files away from where they were
    return operands


def written_paths_in_command(command, root, cwd=None):
    """The project-relative paths a shell command writes: the targets of > and >> (not 2>&1, not /dev/null or
    anything else outside the project), the file arguments of sed -i, tee, touch, truncate, chmod, chown, rm, and
    the target of cp and mv (and the files mv moves away). A command that only reads (cat, grep, ls, git diff,
    sed without -i) writes nothing. Quotes are respected: grep ">" f writes nothing, echo x>>f writes f. [] for a
    command that can't be parsed (an unclosed quote)."""
    found = []
    for words, targets in _write_commands(command):
        for word in targets + _files_written(words):
            rel = relative_path(word.rstrip("/") or word, root, cwd)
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
