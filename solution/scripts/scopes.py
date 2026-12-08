"""Where a record applies: path globs, tool patterns and task words, and once-per-session delivery.

A record is scoped when any of applies.paths, applies.tasks or applies.tools is set. A scoped record is shown only
when a tool touches a matching path or runs a matching command, or when a prompt names one of its tasks, and only
once per session. Records with no scope at all are project-wide: SessionStart shows those.

Python 3.9+, standard library only.
"""
import os
import re
import fnmatch
import json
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
    if "*" in path:
        return _globs_overlap(pattern, path)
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


def _fixed_folder(glob):
    """The folder a glob's literal start names: "wiki" for "wiki/**/*.md", the glob itself when it has no wildcard."""
    m = re.search(r"[*?\[]", glob)
    if not m:
        return glob
    head = glob[:m.start()]
    return head.rsplit("/", 1)[0] if "/" in head else ""


def _globs_overlap(pattern, written):
    """A rule's glob against a path a shell command writes that is itself a glob: a folder written whole
    ("wiki/families/**", "**" for the whole project, from rm -r or find -delete) or a glob kept as written
    (prettier -w "wiki/**/*.md"). True when some file could be both."""
    if written == "**":
        return True
    folder = written[:-3] if written.endswith("/**") else None
    if folder is not None and "*" not in folder:
        if glob_match(pattern, folder):
            return True
        fixed = _fixed_folder(pattern)
        return "/" in pattern and (fixed == folder or fixed.startswith(folder + "/"))
    if not re.search(r"[*?\[]", pattern):
        return bool(_glob_regex(written).match(pattern)) or _fixed_folder(written).startswith(pattern + "/")
    a, b = _fixed_folder(pattern), _fixed_folder(written)
    return "/" in pattern and (not a or not b or a == b or a.startswith(b + "/") or b.startswith(a + "/"))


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


def _drop_wrappers(words, dropped=None):
    """words without leading VAR=value assignments and wrappers, each with its options ("sudo -u root",
    "env -i", "nice -n 10", "timeout -s KILL 5"), so that the program comes first. dropped, a list, gets the name
    of each wrapper taken off."""
    while words:
        first = os.path.basename(words[0])
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]
        elif first in _WRAPPERS:
            if first == "command" and len(words) > 1 and words[1] in ("-v", "-V"):
                break  # "command -v git" asks where git is; it doesn't run it
            if dropped is not None:
                dropped.append(first)
            words = words[past_options(words, 1, first):]
            if first == "timeout" and words:
                words = words[1:]  # the duration
        else:
            break
    return words


_ASSIGNMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.S)
_VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")


def _substitutions(text):
    """(the bodies of the command substitutions in text, `...` and $(...), outside single quotes; text with each
    backquoted span replaced by one placeholder word, so that the tokenizer does not split it)."""
    bodies, out, i, n, quote = [], [], 0, len(text), None
    while i < n:
        c = text[i]
        if quote == "'":
            quote = None if c == "'" else quote
            out.append(c)
            i += 1
        elif c == "\\" and i + 1 < n:
            out.append(text[i:i + 2])
            i += 2
        elif c == "'" and quote is None:
            quote = "'"
            out.append(c)
            i += 1
        elif c == '"':
            quote = None if quote == '"' else '"'
            out.append(c)
            i += 1
        elif c == "`":
            end = text.find("`", i + 1)
            if end == -1:
                out.append(text[i:])
                break
            bodies.append(text[i + 1:end])
            out.append("_")
            i = end + 1
        elif text.startswith("$(", i) and not text.startswith("$((", i):
            depth, j = 0, i + 1
            while j < n:
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            if j < n:
                bodies.append(text[i + 2:j])
            out.append(text[i:j + 1])
            i = j + 1
        else:
            out.append(c)
            i += 1
    return bodies, "".join(out)


def _expand(words, variables):
    """words with $NAME and ${NAME} replaced by what NAME was set to earlier on the line; a word that is only the
    variable is split as the shell splits it ($cmd set to "git stash" is two words)."""
    if not variables:
        return words
    out = []
    for word in words:
        whole = _VARIABLE.fullmatch(word)
        name = whole and (whole.group(1) or whole.group(2))
        if name in variables:
            out.extend(variables[name].split())
            continue
        out.append(_VARIABLE.sub(lambda m: variables.get(m.group(1) or m.group(2), m.group(0)), word))
    return out


def simple_commands(command, depth=0):
    """The simple commands of a shell command line, each as a list of words, read the way the shell reads them:
    quotes respected, so text inside a quoted argument is never taken for a command of its own. Leading VAR=value
    assignments and wrappers (sudo, env, time, nohup, xargs...) are dropped with their options, and
    `bash -c "..."`, `eval "..."`, backquotes and $(...) are looked inside. A backslash-newline joins the lines, as
    in the shell, and a variable set on the same line ("g=git; $g stash") is read as what it was set to.
    None when the line can't be parsed (unbalanced quotes): such a line matches nothing."""
    if not isinstance(command, str) or depth > 2:
        return None
    command = command.replace("\\\n", "")
    bodies, command = _substitutions(command)
    try:
        lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
        lexer.whitespace_split = True
        lexer.commenters = "#"  # as in bash: a word starting with # starts a comment
        tokens = list(lexer)
    except ValueError:
        return None
    out, words, variables = [], [], {}
    for token in tokens + [";"]:
        if token in _OPERATORS or (token and set(token) <= set(";&|()")):
            words = _expand(words, variables)
            assigns = words[1:] if words[:1] == ["export"] else words
            if assigns and all(_ASSIGNMENT.match(w) for w in assigns):
                for w in assigns:
                    name, value = _ASSIGNMENT.match(w).groups()
                    variables[name] = value
                words = []
                continue
            words = _drop_wrappers(words)
            shell = len(words) >= 3 and os.path.basename(words[0]) in ("bash", "sh", "zsh", "dash") and words[1] == "-c"
            if shell or (len(words) >= 2 and words[0] == "eval"):
                inner = simple_commands(words[2] if shell else " ".join(words[1:]), depth + 1)
                if inner:
                    out.extend(inner)
            elif words:
                out.append(words)
            words = []
        else:
            words.append(token)
    for body in bodies:
        for words in simple_commands(body, depth + 1) or []:
            if words not in out:
                out.append(words)
    return out


# Package scripts: "pnpm db:push", "npm run db:push" and "npx prisma db push" are one command when package.json
# says "db:push": "prisma db push".
_RUNNERS = ("pnpm", "npm", "yarn", "bun")
_LIFECYCLE = frozenset(("test", "start", "stop", "restart"))
# The runners' own commands: "pnpm install" is no script, even with no package.json to ask.
_RUNNER_BUILTINS = frozenset("""
    add audit bin cache ci config create dedupe deploy dlx doctor env exec fetch help i import info init install
    install-test it link list ll ln login logout ls outdated pack patch patch-commit prune publish rebuild remove rm
    root run run-script search self-update server setup store uninstall unlink up update upgrade version view why x
    workspace workspaces pm global licenses owner dist-tag access token team adduser whoami
""".split()) | _LIFECYCLE
_EXEC_PROGRAMS = ("npx", "bunx", "pnpx")
_EXEC_SUBCOMMANDS = {"pnpm": ("exec", "dlx"), "yarn": ("dlx", "exec"), "npm": ("exec", "x"), "bun": ("x",)}
_EXEC_VALUE_OPTIONS = frozenset(("-p", "--package", "-c", "--call", "-w", "--workspace"))
_PACKAGE_CACHE = {}


def package_scripts(root=None):
    """{name: command} of the "scripts" in the project's package.json; None when there is no package.json or it
    can't be read. Read once per hook call (cached by the file's time and size)."""
    path = os.path.join(root or store.project_root(), "package.json")
    try:
        stat = os.stat(path)
    except OSError:
        return None
    key = (path, stat.st_mtime_ns, stat.st_size)
    if key not in _PACKAGE_CACHE:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = None
        if isinstance(data, dict):
            scripts = data.get("scripts") if isinstance(data.get("scripts"), dict) else {}
            _PACKAGE_CACHE[key] = {k: v for k, v in scripts.items() if isinstance(k, str) and isinstance(v, str)}
        else:
            _PACKAGE_CACHE[key] = None
    return _PACKAGE_CACHE[key]


def _exec_target(words):
    """The command a package runner runs for you: "prisma db push" from "npx --yes prisma db push", "pnpm exec
    prisma db push", "yarn dlx ...", "bunx ..."; None for any other command."""
    program = os.path.basename(words[0])
    if program in _EXEC_PROGRAMS:
        i = 1
    elif program in _EXEC_SUBCOMMANDS:
        i = past_options(words, 1, program)
        if i >= len(words) or words[i] not in _EXEC_SUBCOMMANDS[program]:
            return None
        i += 1
    else:
        return None
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "--":
            i += 1
            break
        i += 2 if words[i] in _EXEC_VALUE_OPTIONS else 1
    return words[i:] or None


def _script_call(words, scripts):
    """(script name, its arguments) when words run a package script: "pnpm db:push", "pnpm run db:push", "npm run
    db:push", "yarn db:push", "bun run db:push", "pnpm --filter x db:push". With a package.json (scripts not None)
    only its scripts count; without one, any name that is not the runner's own command."""
    program = os.path.basename(words[0])
    if program not in _RUNNERS:
        return None
    i = past_options(words, 1, program)
    if i >= len(words):
        return None
    explicit = words[i] in ("run", "run-script")
    if explicit:
        i = past_options(words, i + 1, program)
        if i >= len(words):
            return None
    name = words[i]
    if not explicit and (name in _RUNNER_BUILTINS - _LIFECYCLE or (program == "npm" and name not in _LIFECYCLE)):
        return None
    if scripts is not None and name not in scripts:
        return None
    return name, list(words[i + 1:])


def _package_forms(words, scripts, level=0):
    """The ways words can be read as one command: as written; what a package runner runs ("npx prisma db push" is
    also "prisma db push"); and for a script call, the script by its name ("<script>", name) and the first command
    of the script itself, read the same way once more (a script that calls a script)."""
    forms = [list(words)]
    if not words:
        return forms
    target = _exec_target(words)
    if target:
        forms.append(target)
    call = _script_call(words, scripts)
    if call:
        name, args = call
        forms.append(["<script>", name] + args)
        if scripts and level < 2:
            inner = simple_commands(scripts[name])
            if inner:
                for form in _package_forms(inner[0] + args, scripts, level + 1):
                    if form not in forms:
                        forms.append(form)
    return forms


def _needs_packages(words_lists):
    return any(words and os.path.basename(words[0]) in _RUNNERS + _EXEC_PROGRAMS for words in words_lists)


def _project_runner(root):
    for lockfile, runner in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lockb", "bun"),
                             ("bun.lock", "bun")):
        if os.path.exists(os.path.join(root, lockfile)):
            return runner
    return "npm"


def spellings(pattern, root=None, level=0):
    """The ways to run what pattern names, for showing: "pnpm db:push", "pnpm run db:push", and what the script
    runs, "prisma db push", "pnpm exec prisma db push", "npx prisma db push". [pattern] for a command that is no
    package script and that no script runs."""
    words = pattern.split()
    if not words or not (_needs_packages([words]) or os.path.exists(os.path.join(root or store.project_root(),
                                                                                    "package.json"))):
        return [pattern]
    root = root or store.project_root()
    scripts = package_scripts(root)
    out = [pattern]

    def add(text):
        if text not in out:
            out.append(text)

    def runs(command, runner):
        add(command)
        if os.path.basename(command.split()[0]) in _RUNNERS and level < 1:
            for text in spellings(command, root, level + 1):  # a script that runs a script
                add(text)
        elif os.path.basename(command.split()[0]) not in _RUNNERS + _EXEC_PROGRAMS:
            add("%s exec %s" % (runner, command) if runner != "bun" else "bunx " + command)
            add("npx " + command)

    call = _script_call(words, scripts)
    if call:
        name, args = call
        runner = os.path.basename(words[0])
        add(" ".join([runner, "run", name] + args))
        if scripts:
            inner = simple_commands(scripts[name])
            if inner:
                runs(" ".join(inner[0] + args), runner)
        return out
    if scripts:
        runner = _project_runner(root)
        names = [name for name, value in scripts.items() if (simple_commands(value) or [[]])[0] == words]
        for name in names:
            add("%s %s" % (runner, name))
            add("%s run %s" % (runner, name))
        if names:
            runs(pattern, runner)
    return out


def _refspec_destination(word):
    """The branch a git push refspec writes to: main from main, HEAD:main, +main, feature:main, refs/heads/main."""
    dest = word.lstrip("+").rsplit(":", 1)[-1]
    return dest[len("refs/heads/"):] if dest.startswith("refs/heads/") else dest


def _words_match(pattern_words, words):
    """One pattern (as words) against one simple command (as words): see _command_match."""
    lead = []
    for word in pattern_words:
        if word.startswith("-"):
            break
        lead.append(word)
    if lead[1:2] == ["push"] and os.path.basename(lead[0]) == "git":
        lead = lead[:2]  # what follows git push is a remote and refspecs, matched in order: "git push main"
    rest = pattern_words[len(lead):]
    if not words or len(words) < len(lead):
        return False
    position, program = 0, os.path.basename(words[0])
    for i, p in enumerate(lead):
        if i:
            position = past_options(words, position, program)
        if position == len(words):
            return False
        word = words[position]
        if not (fnmatch.fnmatchcase(word, p) or (i == 0 and "/" not in p
                                                   and fnmatch.fnmatchcase(os.path.basename(word), p))):
            return False
        position += 1
    after = words[position:]
    # git push: a word is a refspec, matched by where it writes to; a leading + on one is a force of its own.
    push = program == "git" and lead[1:2] == ["push"]
    options = after + (["--force", "-f"] if push and any(w.startswith("+") and len(w) > 1 for w in after) else [])
    if not all(any(fnmatch.fnmatchcase(w, p) for w in options) for p in rest if p.startswith("-")):
        return False

    def same(word, p):
        return fnmatch.fnmatchcase(word, p) or (push and not word.startswith("-")
                                                and fnmatch.fnmatchcase(_refspec_destination(word), p))

    for p in (p for p in rest if not p.startswith("-")):
        while position < len(words) and not same(words[position], p):
            position += 1
        if position == len(words):
            return False
        position += 1
    return True


# A "*" inside a word, between a word and another word: "git log*main*" is "git log main*". People and Claude
# write Bash patterns as Claude Code's permission globs, where "*" spans spaces; here a pattern is words. A word
# with "." or "/" is a file glob and stays whole ("a*b.ts", "src/**/x.ts").
_STAR_GAP = re.compile(r"(?<=[\w-])\*+(?=[\w-])")


def split_pattern(pattern):
    """A Bash pattern as words, with a "*" between two words read as the gap between them (_STAR_GAP)."""
    words = []
    for word in pattern.split():
        if "." in word or "/" in word:
            words.append(word)
        else:
            words.extend(w for w in _STAR_GAP.sub(" ", word).split())
    return words


def _command_match(pattern, command, root=None):
    """Deterministic match of a pattern like "git push --force*" against a command line. The pattern's leading
    words (the program and its subcommands, up to the first one starting with "-") must be the command's first
    words, in place (the program also by its base name: /usr/bin/git is git), with only options between them:
    "git -C . stash", "git --no-pager stash" and "git -c core.pager=cat stash" are "git stash" (an option that
    takes a value takes the next word with it, per _VALUE_OPTIONS). Every later pattern word must come after
    them: an option (a word starting with "-") anywhere, any other word in order. Each word is a glob
    ("--force*" also takes --force-with-lease, "-f*" takes -f and -fu). So "git push origin main --force" matches
    "git push --force*" and "git push --force* main", and "git push origin main", "git commit -m 'git push
    --force'", "git log stash" and "echo git push --force" do not. A pattern that is only "*" matches every command.
    For git push a word matches a refspec by its destination (HEAD:main, +main, refs/heads/main are main, and a
    leading + is --force). A package script is every way to run it, and what it runs, per the package.json at
    root (by default the project's): "pnpm db:push" also matches "npm run db:push" and "npx prisma db push" when
    the script is "prisma db push", and the other way round."""
    pattern_words = split_pattern(pattern)
    if pattern_words and pattern_words[-1] == "*":
        pattern_words = pattern_words[:-1]
    if not pattern_words:
        return True
    commands = simple_commands(command) or []
    if not commands:
        return False
    scripts = package_scripts(root) if _needs_packages([pattern_words] + commands) else None
    patterns = _package_forms(pattern_words, scripts)
    for words in commands:
        for form in _package_forms(words, scripts):
            if any(_words_match(p, form) for p in patterns):
                return True
    return False


_SPELLINGS_KEY = "_bash_spellings"  # on a record dict: never written (store renders only its fields)
_TRAILING_STAR = re.compile(r"\*+$")
_FORCE = re.compile(r"(?<!\S)--force\*?(?!\S)")


def _bash_spellings(rec, rest, root):
    """[rest, then every other spelling of its command] for a Bash tools pattern: what scopes.spellings gives a
    never-rule's implied command (the script by name and with run, what it runs, bare and through the runner), a
    star the pattern ends with kept on each ("pnpm db:push*" is also "pnpm run db:push*" and "pnpm exec prisma db
    push*"), and -f* beside a --force. Worked out once per record and root, and kept on the record dict."""
    cache = rec.get(_SPELLINGS_KEY)
    key = os.path.realpath(root or store.project_root())
    if not cache or cache[0] != key:
        cache = (key, {})
        rec[_SPELLINGS_KEY] = cache
    if rest not in cache[1]:
        pattern = " ".join(rest.split())
        star = _TRAILING_STAR.search(pattern)
        base = pattern[:star.start()].rstrip() if star else pattern
        out = [rest]
        if base:
            for spelling in spellings(base, key):
                text = spelling + (star.group(0) if star else "")
                if text not in out and text != pattern:
                    out.append(text)
        for text in list(out):
            if _FORCE.search(text):
                alias = _FORCE.sub("-f*", text)
                if alias not in out:
                    out.append(alias)
        cache[1][rest] = out
    return cache[1][rest]


def tool_matches(rec, tool_name, tool_input, rel_paths, root=None):
    """True when one of the record's applies.tools patterns matches this tool call. "Edit" names a tool;
    "Bash:psql*" a tool and a command; "Edit:src/api/**" a tool and a path. A Bash pattern matches every spelling
    of its command (_bash_spellings), as a never-rule's implied command does."""
    for pattern in rec["applies"]["tools"]:
        name, sep, rest = pattern.partition(":")
        if name.strip().lower() not in ("*", (tool_name or "").lower()):
            continue
        if not sep or not rest.strip() or rest.strip() == "*":
            return True
        command = (tool_input or {}).get("command")
        if isinstance(command, str):
            forms = _bash_spellings(rec, rest, root) if name.strip().lower() == "bash" else [rest]
            if any(_command_match(form, command, root) for form in forms):
                return True
        if any(glob_match(rest.strip(), p) for p in rel_paths):
            return True
    return False


def tool_call_matches(rec, tool_name, tool_input, rel_paths, root=None):
    """(True, matching paths) when this tool call is a moment the record is for. With only applies.paths, a
    matching path is enough; with only applies.tools, a matching tool pattern. With both, both must match:
    paths ["dist/**"] and tools ["Edit", "Write"] means editing in dist/, not every edit anywhere."""
    a = rec["applies"]
    hits = paths_match(rec, rel_paths) if a["paths"] else []
    if a["paths"] and a["tools"]:
        return bool(hits) and tool_matches(rec, tool_name, tool_input, rel_paths, root), hits
    if a["paths"]:
        return bool(hits), hits
    if a["tools"]:
        return tool_matches(rec, tool_name, tool_input, rel_paths, root), hits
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
    """[(words, redirection targets written, info)] for each simple command of a shell command line, the words
    with leading assignments and wrappers dropped and `bash -c "..."` looked inside. info: {"xargs": True when
    xargs ran it, "fed_by": the words of the command piped into it}. A subshell's "(" and ")" come as (None, "(",
    {}) and (None, ")", {}). [] when it can't be read."""
    if not isinstance(command, str) or depth > 2:
        return []
    try:
        tokens = _shell_tokens(command)
    except _Unbalanced:
        return []
    out, words, targets, previous, piped = [], [], [], None, False
    for token in tokens + [("op", ";")]:
        if token[0] == "word":
            words.append(token[1])
        elif token[0] == "redirect":
            op, target = token[1], token[2]
            fd = re.fullmatch(r"\d+|-", target or "-")
            if (op.startswith((">", "&>")) or op == "<>") and not (op == ">&" and fd) and target:
                targets.append(target)
        else:
            dropped = []
            words = _drop_wrappers(words, dropped)
            if len(words) >= 3 and os.path.basename(words[0]) in ("bash", "sh", "zsh", "dash") and words[1] == "-c":
                out.extend(_write_commands(words[2], depth + 1))
                if targets:
                    out.append(([], targets, {}))
            elif words or targets:
                out.append((words, targets, {"xargs": "xargs" in dropped, "fed_by": previous if piped else None}))
            if words:
                previous = words
            piped = token[1] in ("|", "|&")
            if token[1] in ("(", ")"):
                out.append((None, token[1], {}))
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


_GLOB = re.compile(r"[*?\[]")


def _folder_of(word):
    """word as "<folder>/**", the whole folder it names: for a glob, its fixed folder (wiki/families/*.md is
    wiki/families/**)."""
    glob = _GLOB.search(word)
    if glob:
        head = word[:glob.start()]
        word = head.rsplit("/", 1)[0] if "/" in head else "."
    return word.rstrip("/") + "/**" if word.rstrip("/") else "/**"


def _find_starts(words):
    """The folders find searches: the words after find and its -H/-L/-P options, up to the first expression."""
    i = 1
    while i < len(words) and words[i] in ("-H", "-L", "-P", "-E", "-X", "-d", "-s", "-x"):
        i += 1
    starts = []
    while i < len(words) and not words[i].startswith("-") and words[i] not in ("(", "!", ")"):
        starts.append(words[i])
        i += 1
    return starts or ["."]


_DELETERS = ("rm", "rmdir", "unlink")


def _find_written(words):
    """find ... -delete, find ... -exec rm: every folder it searches, whole."""
    deletes = "-delete" in words or any(
        w in ("-exec", "-execdir", "-ok", "-okdir") and i + 1 < len(words)
        and os.path.basename(words[i + 1]) in _DELETERS for i, w in enumerate(words))
    return [_folder_of(start) for start in _find_starts(words)] if deletes else []


def _fed_paths(fed):
    """What find or ls feeds into a pipe: its first path, as "<folder>/**"."""
    program = os.path.basename(fed[0]) if fed else ""
    if program == "find":
        return [_folder_of(_find_starts(fed)[0])]
    if program == "ls":
        paths = [w for w in fed[1:] if not w.startswith("-")]
        return [_folder_of(paths[0])] if paths else []
    return []


def _git_written(words):
    """The files a git command changes in the working tree: checkout -- <paths>, restore <paths> (not --staged
    alone), clean -f [<paths>] (the whole folder when none)."""
    i = past_options(words, 1, "git")
    if i >= len(words):
        return []
    sub, args = words[i], words[i + 1:]
    if sub == "checkout":
        return args[args.index("--") + 1:] if "--" in args else []
    if sub == "restore":
        staged = any(w in ("--staged", "-S") for w in args)
        if staged and not any(w in ("--worktree", "-W") for w in args):
            return []
        return _operands([sub] + args, {"-s", "--source"})
    if sub == "clean":
        flags = [w for w in args if w.startswith("-") and w != "--"]
        short = "".join(w[1:] for w in flags if not w.startswith("--"))
        if not ("f" in short or "--force" in flags) or "n" in short or "--dry-run" in flags:
            return []
        return _operands([sub] + args, {"-e", "--exclude"}) or ["**"]
    return []


# Formatters that write the files they are given: {(program, subcommand): (an option that makes it write, or None
# when it writes by default; options that make it only check; options that take a value)}.
_PRETTIER_VALUES = {"--config", "--ignore-path", "--plugin", "--parser", "--stdin-filepath", "--cache-location",
                    "--cache-strategy", "--log-level", "--config-precedence", "--end-of-line", "--trailing-comma",
                    "--print-width", "--tab-width", "--arrow-parens", "--prose-wrap", "--quote-props",
                    "--embedded-language-formatting", "--html-whitespace-sensitivity", "--object-wrap"}
_ESLINT_VALUES = {"-c", "--config", "--ext", "--rule", "-f", "--format", "-o", "--output-file", "--parser",
                  "--parser-options", "--plugin", "--ignore-path", "--ignore-pattern", "--rulesdir",
                  "--resolve-plugins-relative-to", "--cache-location", "--cache-strategy", "--max-warnings", "--env",
                  "--global", "--fix-type"}
_BIOME_WRITE = {"--write", "--apply", "--apply-unsafe", "--fix", "--unsafe"}
_BIOME_VALUES = {"--config-path", "--max-diagnostics", "--stdin-file-path", "--vcs-root", "--log-level",
                 "--log-kind", "--colors", "--diagnostic-level", "--reporter"}
_BLACK_VALUES = {"-l", "--line-length", "-t", "--target-version", "--config", "--include", "--exclude",
                 "--extend-exclude", "--force-exclude", "--stdin-filename", "-W", "--workers", "--required-version",
                 "--python-cell-magics"}
_RUFF_VALUES = {"--config", "--line-length", "--target-version", "--exclude", "--extend-exclude", "--select",
                "--ignore", "--extend-select", "--stdin-filename", "--cache-dir", "--output-format", "-o",
                "--output-file", "--range"}
_FORMATTERS = {
    ("prettier", None): ({"--write", "-w"}, {"--check", "-c", "--list-different", "-l"}, _PRETTIER_VALUES),
    ("eslint", None): ({"--fix"}, set(), _ESLINT_VALUES),
    ("biome", "format"): (_BIOME_WRITE, set(), _BIOME_VALUES),
    ("biome", "check"): (_BIOME_WRITE, set(), _BIOME_VALUES),
    ("biome", "lint"): (_BIOME_WRITE, set(), _BIOME_VALUES),
    ("black", None): (None, {"--check", "--diff"}, _BLACK_VALUES),
    ("ruff", "format"): (None, {"--check", "--diff"}, _RUFF_VALUES),
    ("ruff", "check"): ({"--fix"}, {"--diff"}, _RUFF_VALUES),
    ("gofmt", None): ({"-w"}, set(), {"-r"}),
    ("rustfmt", None): (None, {"--check"}, {"--edition", "--config-path", "--config", "--emit", "--color",
                                            "--style-edition"}),
}


def _formatter_written(words):
    program = os.path.basename(words[0])
    sub = words[1] if len(words) > 1 and (program, words[1]) in _FORMATTERS else None
    spec = _FORMATTERS.get((program, sub))
    if not spec:
        return []
    writes, checks, values = spec
    if writes and not any(w in writes or w.split("=", 1)[0] in writes for w in words):
        return []
    if any(w in checks for w in words):
        return []
    return [w for w in _operands(words[1:] if sub else words, values) if w]


def _files_written(words, info=None):
    """The file words a simple command (program first) changes, from the program and its arguments. Run by xargs
    and fed by find or ls (find wiki | xargs rm), the folder they list, whole."""
    program = os.path.basename(words[0]) if words else ""
    if program == "dd":
        return [w[3:] for w in words[1:] if w.startswith("of=")]
    if program == "git":
        return _git_written(words)
    if program == "find":
        return _find_written(words)
    if (program, words[1] if len(words) > 1 else None) in _FORMATTERS or (program, None) in _FORMATTERS:
        return _formatter_written(words)
    if program not in _WRITERS:
        return []
    if info and info.get("xargs") and program in _DELETERS:
        return [w for w in _operands(words, _WRITERS[program]) if w and w != "{}"] + _fed_paths(info.get("fed_by"))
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


def _cd(here, words):
    """Where `cd <dir>` leaves the shell, from here; None when it can't be told (cd alone, cd -, cd ~, a variable)."""
    args = [w for w in words[1:] if not w.startswith("-") or w == "-"]
    if not args or args[0] == "-" or args[0].startswith("~") or "$" in args[0]:
        return None
    if os.path.isabs(args[0]):
        return args[0]
    return os.path.join(here, args[0]) if here else None


def written_paths_in_command(command, root, cwd=None):
    """The project-relative paths a shell command writes: the targets of > and >> (not 2>&1, not /dev/null or
    anything else outside the project), the file arguments of sed -i, tee, touch, truncate, chmod, chown, rm, the
    target of cp and mv (and the files mv moves away), git checkout -- / restore / clean -f, a formatter that
    writes (prettier --write, eslint --fix, black, ruff format, gofmt -w, rustfmt, biome --write), and the folder
    find -delete, find -exec rm or find/ls | xargs rm empties ("<folder>/**"; "**" for the whole project). A
    relative path is read from where `cd` left the shell on that line. A command that only reads (cat, grep, ls,
    git diff, sed without -i, prettier --check) writes nothing. Quotes are respected: grep ">" f writes nothing,
    echo x>>f writes f. [] for a command that can't be parsed (an unclosed quote)."""
    found, here, stack = [], cwd or root, []
    for words, targets, info in _write_commands(command):
        if words is None:
            if targets == "(":
                stack.append(here)
            elif stack:
                here = stack.pop()
            continue
        if words and words[0] == "cd":
            here = _cd(here, words)
            continue
        for word in targets + _files_written(words, info):
            if here is None and not os.path.isabs(word):
                continue
            rel = relative_path(word.rstrip("/") or word, root, here)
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
