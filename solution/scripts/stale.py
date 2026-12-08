"""Find what a record or a CLAUDE.md line points at (a path, a package.json script, a make target, a command)
and check that it is still there.

    Project(root)                 what the project has: files, package.json scripts, make targets (read once)
    references(text)              the things a piece of text points at
    record_references(rec)        the same for a record: its what, applies.paths and applies.tools
    missing(refs, project)        the references that are no longer there, each with a sentence saying so
    claude_md_lines(root)         (file, line number, line) for each line of the project's CLAUDE.md files

Built to stay quiet when unsure. A missing path counts only if it was there once (in git's history, or seen by an
earlier check): a rule for a folder still to be made is not stale. A path git ignores (.env, dist/), a program
found on PATH, or a word found anywhere in the project counts as there. It changes no project file.
"""
import collections
import difflib
import json
import os
import re
import shutil
import subprocess
import time

import conditions

Ref = collections.namedtuple("Ref", "kind value shown")  # kind: path | script | target | command

_EXTENSIONS = set("""
py js ts tsx jsx mjs cjs json md mdx yml yaml toml sh bash zsh rb go rs java kt kts php sql html css scss sass less
txt lock env ini cfg conf xml gradle swift c h cc cpp hpp cs vue svelte proto graphql tf lua pl ex exs erl dart r
""".split())
_KNOWN_FILES = {"Makefile", "makefile", "GNUmakefile", "Dockerfile", "Gemfile", "Procfile", "Rakefile", "Justfile",
                "justfile", "Brewfile", "Pipfile", "Vagrantfile", "Jenkinsfile", "LICENSE", "CODEOWNERS"}
_SKIP_DIRS = {".git", "node_modules", "vendor", ".venv", "venv", "__pycache__", "dist", "build", ".next", "target",
              ".tox", ".mypy_cache", ".pytest_cache", "coverage", ".idea", ".vscode"}
_RUNNERS = ("npm", "pnpm", "yarn", "bun")
_NPM_SHORT = {"test": "test", "t": "test", "tst": "test", "start": "start", "stop": "stop", "restart": "restart"}
_RUNNER_BUILTINS = set("""
install i in ins add remove rm uninstall un update up upgrade exec dlx x create init publish link ln unlink outdated
list ls la ll why audit config c get set store import rebuild rb prune patch patch-commit help info view v version
login logout whoami cache global workspace workspaces plugin dedupe ci clean-install pack run-script explain
fund doctor search s owner team access token profile deprecate dist-tag star stars unstar bin root prefix env
node setup licenses policies constraints dlx bunx pm build-only upgrade-interactive self-update
""".split())
_SHELL_WORDS = set("""
cd export echo source set unset alias eval exec env sudo time nohup then else fi do done for while if case esac
true false test [ printf read
""".split())
_RUN_VERB = r"(?:run|running|runs|use|using|uses|call|calling|type|execute|executing|try|via|with|invoke)"
_PROSE_WORDS = set("""
to for with the a an and or in on at by of from into instead first again before after when if so as is are was
only always never also then this that it its your our their all every each any some here there now
""".split())
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_FENCE = re.compile(r"^\s*(```|~~~)")
_TOKEN_STRIP = "()[]{}<>\"',.;:!?*"
_PATH_TOKEN = re.compile(r"^(?:\./)?[\w.@+-]+(?:/[\w.@*+-]+)*/?$")


# ---------------------------------------------------------------------------------------------------------------
# What a text points at


def _code_parts(text):
    """The code in a piece of markdown: `spans`, and whole lines inside ``` fences or starting with "$ "."""
    parts, in_fence = [], False
    for line in text.splitlines():
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            parts.append(line.strip())
        elif line.strip().startswith("$ "):
            parts.append(line.strip()[2:])
        else:
            parts.extend(_CODE_SPAN.findall(line))
    return parts


def _simple_commands(code):
    """'cd x && FOO=1 make test | tee out' -> [['make', 'test'], ['tee', 'out']]."""
    commands = []
    for piece in re.split(r"&&|\|\||[;|]", code):
        words = piece.split()
        while words and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]) or words[0] in ("sudo", "time", "nohup", "exec")):
            words = words[1:]
        if words and words[0] in ("cd", "export", "source", "."):
            continue
        if words:
            commands.append(words)
    return commands


def _runner_ref(words, shown):
    """A Ref for 'npm run build', 'pnpm test', 'make check' and the like; None for 'npm install' and others."""
    program = os.path.basename(words[0])
    args = [w for w in words[1:]]
    if program == "make":
        targets = []
        for word in args:
            if word.startswith("-"):
                if word in ("-C", "-f", "--directory", "--file"):
                    return None  # another folder or makefile: not ours to judge
                continue
            if "=" in word:
                continue
            if not re.match(r"^[\w./-]+$", word):
                break
            targets.append(word)
        return [Ref("target", t, shown) for t in targets] or None
    if program not in _RUNNERS or not args:
        return None
    first = args[0]
    if first in ("run", "run-script"):
        if len(args) < 2 or args[1].startswith("-"):
            return None
        return [Ref("script", args[1], shown)]
    if program == "npm":
        name = _NPM_SHORT.get(first)
        return [Ref("script", name, shown)] if name else None
    if first.startswith("-") or first in _RUNNER_BUILTINS or not re.match(r"^[\w:.-]+$", first):
        return None
    if program == "bun" and (first in ("test", "build") or "." in first or "/" in first):
        return None  # bun test / bun build / bun file.ts are bun's own
    return [Ref("script", first, shown)]


def _path_ref(token, in_code, root):
    if in_code:
        token = token.strip("\"'`").rstrip(",.;:")
    else:
        token = token.lstrip("([{<\"'").rstrip(_TOKEN_STRIP)
    is_dir = token.endswith("/")
    if not token or "://" in token or token.startswith(("/", "~", "$", "-", "@")) or "<" in token or ".." in token:
        return None
    if not _PATH_TOKEN.match(token) or re.match(r"^v?\d+(\.\d+)*$", token):
        return None
    rel = (token[2:] if token.startswith("./") else token).rstrip("/")
    base = rel.split("*", 1)[0].rsplit("/", 1)[0] if "*" in rel else rel
    if not base or base in (".", ""):
        return None
    name = rel.rstrip("/").rsplit("/", 1)[-1]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name.strip(".") else ""
    looks_like_file = (ext in _EXTENSIONS or name in _KNOWN_FILES or (name.startswith(".") and len(name) > 2)
                       or is_dir)
    if "/" in rel:
        first = rel.split("/", 1)[0]
        if not (in_code or token.startswith("./") or looks_like_file or os.path.isdir(os.path.join(root, first))):
            return None  # "and/or", "npm/yarn", "CI/CD"
    elif not (token.startswith("./") or in_code and looks_like_file):
        return None  # a bare file name is a path only in code: "Node.js" in prose is not
    return Ref("path", base, token)


def references(text, root):
    """Every path, script, make target and command the text points at, in order, without repeats."""
    refs = []
    code_parts = _code_parts(text)
    for code in code_parts:
        commands = _simple_commands(code)
        for words in commands:
            shown = " ".join(words)
            runner = _runner_ref(words, shown)
            if runner:
                refs.extend(runner)
                continue
            program = words[0]
            if os.path.basename(program) in _RUNNERS + ("make",):
                continue  # npm install, make -C x: the runner itself is not what may be gone
            path = _path_ref(program, True, root) if ("/" in program or "." in program) else None
            if path:
                refs.append(path)
            elif (len(words) > 1 or len(commands) > 1) and re.match(r"^[a-z][\w.+-]*$", program) \
                    and program not in _SHELL_WORDS:
                refs.append(Ref("command", program, shown))
            for word in words[1:]:
                if "/" in word or "." in word:
                    ref = _path_ref(word, True, root)
                    if ref:
                        refs.append(ref)
    prose = _CODE_SPAN.sub(" ", "\n".join(l for l in text.splitlines() if not _FENCE.match(l)))
    # In prose a command counts only after a verb like "run" ("make sure" is English), and only its first word or
    # two: "run make test before pushing" is `make test`.
    for m in re.finditer(r"\b%s\s+(?:the\s+)?(?:command\s+)?((?:npm|pnpm|yarn|bun|make)(?:\s+[\w:./=-]+){1,2})"
                         % _RUN_VERB, prose, re.I):
        words = [w.rstrip(".:,;") for w in m.group(1).split()]
        if words[1].lower() in _PROSE_WORDS:
            continue  # "use yarn to install", "run make with care": English, not a target
        words = words[:2] if words[0] == "make" or words[1] != "run" else words[:3]
        refs.extend(_runner_ref(words, " ".join(words)) or [])
    for m in re.finditer(r"\b(?:npm|pnpm|yarn|bun)\s+run\s+[\w:-]+(?:\.[\w-]+)*", prose):
        words = m.group(0).split()
        refs.extend(_runner_ref(words, m.group(0)) or [])
    for token in prose.split():
        ref = _path_ref(token, False, root)
        if ref:
            refs.append(ref)
    seen, out = set(), []
    for ref in refs:
        if (ref.kind, ref.value) not in seen:
            seen.add((ref.kind, ref.value))
            out.append(ref)
    return out


def record_references(rec, root):
    """What a record points at: paths and commands in its what, its applies.paths, the commands of applies.tools.
    The until condition is left out: what it names is meant to come and go."""
    refs = list(references(rec.get("what", ""), root))
    for pattern in rec.get("applies", {}).get("paths", []):
        ref = _path_ref(pattern.strip(), True, root) if pattern.strip() else None
        if ref:
            refs.append(ref)
    for pattern in rec.get("applies", {}).get("tools", []):
        tool, _, command = pattern.partition(":")
        command = command.replace("*", " ").strip()
        if tool.strip().lower() == "bash" and command:
            for words in _simple_commands(command):
                runner = _runner_ref(words, " ".join(words))
                if runner:
                    refs.extend(runner)
                elif "/" in words[0]:
                    ref = _path_ref(words[0], True, root)
                    if ref:
                        refs.append(ref)
    until_form, until = conditions.parse(rec.get("until", ""))
    named = until.get("path", "").strip("\"'`").rstrip("/")
    seen, out = set(), []
    for ref in refs:
        if named and ref.kind == "path" and (ref.value == named or ref.value.startswith(named + "/")):
            continue
        if (ref.kind, ref.value) not in seen:
            seen.add((ref.kind, ref.value))
            out.append(ref)
    return out


# ---------------------------------------------------------------------------------------------------------------
# What the project has


class Project(object):
    def __init__(self, root, budget=4.0, seen_file=None):
        self.root = root
        self.deadline = time.time() + budget
        self.seen_file = seen_file
        self._seen = None
        self._present = set()
        self._files = None
        self._scripts = None
        self._targets = None
        self._found_words = {}

    def files(self):
        """Project files, relative, as git sees them (tracked and untracked, not ignored), else by walking."""
        if self._files is None:
            out = conditions.git(self.root, "ls-files", "-co", "--exclude-standard", "-z")
            if out is not None:
                deleted = set((conditions.git(self.root, "ls-files", "-d", "-z") or "").split("\0"))
                files = [f for f in out.split("\0") if f and f not in deleted]
            else:
                files = []
                for folder, dirs, names in os.walk(self.root):
                    dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".claude")]
                    rel = os.path.relpath(folder, self.root)
                    files.extend(n if rel == "." else os.path.join(rel, n) for n in names)
                    if len(files) > 20000 or time.time() > self.deadline:
                        break
            self._files = [f for f in files[:20000] if not f.startswith((".claude/memory/", ".claude/rules/"))]
        return self._files

    def scripts(self):
        """name -> package.json it is in, for every package.json in the project; None when there is none."""
        if self._scripts is None:
            found = {}
            manifests = [f for f in self.files() if os.path.basename(f) == "package.json"]
            if os.path.isfile(os.path.join(self.root, "package.json")) and "package.json" not in manifests:
                manifests.insert(0, "package.json")
            for rel in manifests[:50]:
                try:
                    with open(os.path.join(self.root, rel), encoding="utf-8") as f:
                        data = json.load(f)
                except (OSError, ValueError):
                    continue
                scripts = data.get("scripts") if isinstance(data, dict) else None
                if isinstance(scripts, dict):
                    for name in scripts:
                        found.setdefault(name, rel)
            self._scripts = found if manifests else None
        return self._scripts

    def targets(self):
        """Every make target of the project's makefiles ("%" when a pattern rule takes any); None when none."""
        if self._targets is None:
            names = set()
            makefiles = [f for f in self.files() if os.path.basename(f) in ("Makefile", "makefile", "GNUmakefile")
                         or f.endswith(".mk")]
            for rel in ("Makefile", "makefile", "GNUmakefile"):
                if os.path.isfile(os.path.join(self.root, rel)) and rel not in makefiles:
                    makefiles.insert(0, rel)
            for rel in makefiles[:50]:
                try:
                    with open(os.path.join(self.root, rel), encoding="utf-8", errors="replace") as f:
                        text = f.read(1024 * 1024)
                except OSError:
                    continue
                for m in re.finditer(r"^([^\s:#=][^:=#]*?)\s*::?(?!=)", text, re.M):
                    for name in m.group(1).split():
                        if not name.startswith("."):  # .PHONY, .DEFAULT and the like
                            names.add("%" if "%" in name else name)
            self._targets = names if makefiles else None
        return self._targets

    def has_path(self, rel):
        there = os.path.lexists(os.path.join(self.root, rel))
        if not there and "/" not in rel:  # a bare file name: anywhere in the project will do
            there = any(os.path.basename(f) == rel for f in self.files())
        if there:
            self._present.add(rel)
        return there

    def seen(self):
        """Paths an earlier check found present (kept in seen_file between sessions)."""
        if self._seen is None:
            self._seen = set()
            if self.seen_file:
                try:
                    with open(self.seen_file, encoding="utf-8") as f:
                        data = json.load(f)
                    self._seen = {p for p in data if isinstance(p, str)} if isinstance(data, list) else set()
                except (OSError, ValueError):
                    pass
        return self._seen

    def save_seen(self):
        """Remember the paths found present this time, so that their going away later can be told apart from a
        path that never existed (a rule for a folder still to be made is not stale)."""
        if not self.seen_file or self._present <= self.seen():
            return
        paths = sorted(self.seen() | self._present)[-2000:]
        tmp = self.seen_file + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(paths, f)
            os.replace(tmp, self.seen_file)
        except OSError:
            pass

    def existed(self, rel):
        """Whether a path that is missing now was ever there: seen by an earlier check, or in git's history."""
        if rel in self.seen():
            return True
        if "/" not in rel and not os.path.dirname(rel):
            log = conditions.git(self.root, "log", "--all", "-n", "1", "--format=%h", "--", ":(glob)**/" + rel)
        else:
            log = conditions.git(self.root, "log", "--all", "-n", "1", "--format=%h", "--", rel)
        return bool(log and log.strip())

    def ignored(self, paths):
        """The paths git would ignore (.env, dist/...): their being gone says nothing."""
        if not paths:
            return set()
        try:
            proc = subprocess.run(["git", "check-ignore", "--no-index", "--stdin"], cwd=self.root,
                                  input="\n".join(paths), capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return set()
        return {line.strip() for line in proc.stdout.splitlines() if line.strip()}

    def words_found(self, words):
        """The words that appear (as whole words) in some project file other than CLAUDE.md. When the time runs
        out, the words not searched yet count as found: unsure means quiet."""
        todo = {w for w in words if w not in self._found_words}
        if todo:
            pattern = re.compile(r"(?<![\w-])(%s)(?![\w-])" % "|".join(re.escape(w) for w in sorted(todo)))
            left = set(todo)
            for rel in self.files():
                if not left:
                    break
                if time.time() > self.deadline:
                    for w in left:
                        self._found_words[w] = True
                    left = set()
                    break
                if os.path.basename(rel) in ("CLAUDE.md", "CLAUDE.local.md"):
                    continue
                path = os.path.join(self.root, rel)
                try:
                    if os.path.getsize(path) > 1024 * 1024:
                        continue
                    with open(path, encoding="utf-8", errors="ignore") as f:
                        text = f.read()
                except OSError:
                    continue
                for m in pattern.finditer(text):
                    if m.group(1) in left:
                        left.discard(m.group(1))
                        self._found_words[m.group(1)] = True
            for w in left:
                self._found_words[w] = False
        return {w for w in words if self._found_words.get(w)}


# ---------------------------------------------------------------------------------------------------------------
# Is it still there?


def _close(name, names):
    near = difflib.get_close_matches(name, sorted(names), n=3, cutoff=0.5)
    return near or sorted(n for n in names if n != "%")[:5]


def missing(refs, project, skip=()):
    """[(ref, sentence)] for each reference that is no longer there."""
    out, gone_paths = [], []
    for ref in refs:
        if ref.value in skip or ref.shown in skip:
            continue
        if ref.kind == "path":
            if not project.has_path(ref.value):
                gone_paths.append(ref)
        elif ref.kind == "script":
            scripts = project.scripts()
            if scripts is None:
                if project.existed("package.json"):
                    out.append((ref, "package.json (for `%s`) is no longer there" % ref.shown))
            elif ref.value not in scripts:
                out.append((ref, 'the package.json script "%s" (for `%s`) is no longer there (scripts now: %s)'
                            % (ref.value, ref.shown, ", ".join(_close(ref.value, scripts)) or "none")))
        elif ref.kind == "target":
            targets = project.targets()
            if targets is None:
                if project.existed("Makefile"):
                    out.append((ref, "the Makefile (for `%s`) is no longer there" % ref.shown))
            elif ref.value not in targets and "%" not in targets:
                out.append((ref, 'the make target "%s" (for `%s`) is no longer there (targets now: %s)'
                            % (ref.value, ref.shown, ", ".join(_close(ref.value, targets)) or "none")))
    ignored = project.ignored([r.value for r in gone_paths])
    for ref in gone_paths:
        if ref.value not in ignored and project.existed(ref.value):
            # git knows a rename ("git mv a b"); a similar name is only a guess
            near = [renamed_to(ref, project)]
            if not near[0]:
                near = difflib.get_close_matches(ref.value, project.files(), n=1, cutoff=0.75)
            hint = " (maybe %s?)" % near[0] if near else ""
            out.append((ref, "%s is no longer there%s" % (ref.value, hint)))
    commands = [r for r in refs if r.kind == "command" and r.value not in skip and shutil.which(r.value) is None
                and r.value not in (project.scripts() or {}) and r.value not in (project.targets() or set())]
    found = project.words_found({r.value for r in commands})
    for ref in commands:
        if ref.value not in found:
            out.append((ref, 'the command "%s" (for `%s`) is no longer there: not installed, and nothing in the '
                             "project mentions it" % (ref.value, ref.shown)))
    order = {id(r): i for i, r in enumerate(refs)}
    out.sort(key=lambda pair: order.get(id(pair[0]), 0))
    return out


def _diff_names(diff, pattern):
    """(removed, added) names matched by pattern on the - and + lines of a unified diff."""
    removed, added = set(), set()
    for line in diff.splitlines():
        if line[:1] in "-+" and not line.startswith(("---", "+++")):
            m = pattern.match(line[1:])
            if m:
                (removed if line[0] == "-" else added).update(n for n in m.group(1).split() if not n.startswith("."))
    return removed, added


def renamed_to(ref, project):
    """What a gone script, make target or path was renamed to, from git (the working tree first, then the commit
    that removed it), or None when git shows no single clear rename."""
    root = project.root
    if ref.kind in ("target", "script"):
        if ref.kind == "target":
            files = [f for f in project.files() if os.path.basename(f) in ("Makefile", "makefile", "GNUmakefile")]
            pattern = re.compile(r"^([^\s:#=][^:=#]*?)\s*::?(?!=)")
            now = project.targets() or set()
        else:
            files = [f for f in project.files() if os.path.basename(f) == "package.json"]
            pattern = re.compile(r'^\s*"([^"]+)"\s*:')
            now = set(project.scripts() or {})
        if not files:
            return None
        diffs = [conditions.git(root, "diff", "HEAD", "-U0", "--", *files) or ""]
        commit = conditions.git(root, "log", "-1", "--format=%H", "-G", re.escape(ref.value), "--", *files)
        if commit and commit.strip():
            diffs.append(conditions.git(root, "show", "--format=", "-U0", commit.strip(), "--", *files) or "")
        for diff in diffs:
            removed, added = _diff_names(diff, pattern)
            new = (added - removed) & now
            if ref.value in removed and len(new) == 1:
                return new.pop()
        return None
    if ref.kind == "path":
        value = ref.value.rstrip("/")
        status = conditions.git(root, "status", "--porcelain", "-M") or ""
        pairs = [line[3:].split(" -> ", 1) for line in status.splitlines() if line[:1] == "R" and " -> " in line]
        last = conditions.git(root, "diff", "--name-status", "-M", "HEAD~1..HEAD") or ""
        pairs += [line.split("\t")[1:3] for line in last.splitlines() if line.startswith("R")]
        commit = conditions.git(root, "log", "-1", "--format=%H", "--diff-filter=D", "--", value)
        if commit and commit.strip():
            shown = conditions.git(root, "show", "-M", "--name-status", "--format=", commit.strip()) or ""
            pairs += [line.split("\t")[1:3] for line in shown.splitlines() if line.startswith("R")]
        targets = set()
        for pair in pairs:
            if len(pair) != 2:
                continue
            old, new = pair
            if old == value:
                targets.add(new)
            elif old.startswith(value + "/") and new.endswith(old[len(value):]):
                targets.add(new[: len(new) - len(old) + len(value)])
        if len(targets) == 1:
            target = targets.pop()
            return target if os.path.lexists(os.path.join(root, target)) else None
    return None


def claude_md_lines(root):
    """(file, line number, line) for each non-empty line of the project's CLAUDE.md files. A line inside a ```
    block comes back wrapped in a fence of its own, so it is read as code."""
    out = []
    for rel in ("CLAUDE.md", os.path.join(".claude", "CLAUDE.md")):
        path = os.path.join(root, rel)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        in_fence = False
        for number, line in enumerate(lines, 1):
            if _FENCE.match(line):
                in_fence = not in_fence
                continue
            if line.strip():
                out.append((rel, number, ("```\n%s\n```" % line) if in_fence else line))
    return out


def check_claude_md(root, project):
    """[(file, line number, line, [sentences])] for the CLAUDE.md lines that point at something gone."""
    out = []
    for rel, number, line in claude_md_lines(root):
        gone = missing(references(line, root), project)
        if gone:
            shown = line.replace("```\n", "").replace("\n```", "").strip()
            out.append((rel, number, shown, [sentence for _, sentence in gone]))
    return out
