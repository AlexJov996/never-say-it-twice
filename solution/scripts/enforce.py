"""Stop a rule being broken again: count breaches of "never" / "don't" rules, and block once they keep happening.

    is_never_rule(rec)                      the rule forbids something ("Never git push --force", "Don't edit dist/")
    action_matches(rec, tool, input, paths) the tool call is what the rule's applies.tools / applies.paths describe
    summary(tool, input, root)              a short, scrubbed description of the call, for log.md
    breaches(hook_input)                    PostToolUse: count each never-rule this completed call broke
    blocking(hook_input)                    PreToolUse: the records with enforce "block" this call would break

Matching is code, never a judgment call: the command pattern is matched word by word (scopes._command_match,
quote-aware, with options between the program and its subcommand passed over, so "git -C . stash" is
"git stash"), paths by glob (scopes.glob_match). A rule scoped only to paths is about changing those files, so
only Write, Edit, MultiEdit and NotebookEdit can break it (and Read, when the rule's what says "read"), and a Bash
call that writes there (scopes.written_paths_in_command: sed -i, > and >>, tee, cp, mv, rm, touch...).
A never-rule with neither applies.tools nor applies.paths (as the Stop hook and /remember save most of them) is
matched on the command its what names (implied_commands): "Never run git stash in this repo" is Bash `git stash`;
else on the path it names, when that path is in the project (implied_paths): "Don't touch wiki/families" is an edit
under wiki/families/. It is not made scoped for that, so it is still shown at every session start.
A never-rule about the project's code (is_code_rule: "Never read `wiki/` with `fs` in a loader") is matched against
no call at all: it only reminds.
"""
import os
import re
import shutil

import scopes
import store
import tidy

WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")


def is_never_rule(rec):
    return tidy.polarity(rec["what"]) == "-"


# Programs a rule can name without "run" before them: "Never use npm", "Never git push --force". Any other program
# needs backticks, or "run" / "execute" / "call" before it and to be on PATH, so "Never touch the database" is no
# rule about touch.
KNOWN_PROGRAMS = frozenset("""
    git gh hg svn npm npx pnpm yarn bun node deno python python3 pip pip3 pipx poetry uv pipenv conda ruby gem bundle
    rails rake php composer artisan go cargo rustup java mvn gradle dotnet make cmake docker docker-compose podman
    kubectl helm terraform tofu ansible aws gcloud az firebase vercel netlify heroku fly flyctl psql mysql mongo
    mongosh redis-cli sqlite3 rm mv cp chmod chown curl wget ssh scp rsync brew apt apt-get yum dnf pacman
    systemctl killall pkill dd mkfs truncate prisma drizzle-kit supabase wrangler
""".split())

_RUN_VERB = r"(?:run|running|execute|executing|exec|call|calling|invoke|invoking|type|typing|%s)" % tidy.FOREIGN_RUN_VERBS
_USE_VERB = r"(?:use|using|do|doing|try|trying|%s)" % tidy.FOREIGN_USE_VERBS
# "ne" / "не" after "nikad": "Nikad ne pokreći git stash".
_LEAD_VERB = re.compile(r"^(?:(?:ever|again|just|ne|не)\s+)*(?:(%s|%s)\s+)?" % (_RUN_VERB, _USE_VERB), re.I)
# A German infinitive after the command: "Nie git stash ausführen", "Kein npm verwenden".
# Only German infinitives: "Never make run" keeps its "run".
_TRAILING_VERB = re.compile(r"\s+(ausf(?:ü|ue)hren|aufrufen|starten|laufen\s+lassen|verwenden|benutzen|nutzen)$", re.I)
# Where the forbidden part ends: a clause break, or a word that starts a reason, condition or alternative. A colon
# breaks only before a space, so script names like db:export, build:prod and test:e2e stay whole; nothing inside
# backticks breaks (see _clause_end).
_CLAUSE_END = re.compile(r"\s*(?:[,;(]|:(?=\s|$)|\s-+\s|\s—|\s(?:because|since|unless|until|when|whenever|while|if|but|"
                         r"instead|otherwise|so that|as it|as they|use|prefer)\b"
                         # The same in Serbian (Latin, Cyrillic), German, Spanish and French.
                         r"|\s(?:jer|zato\s+[šs]to|po[šs]to|umesto|ina[čc]e|јер|зато\s+што|пошто|уместо|иначе|weil|denn|"
                         r"sonst|statt|anstatt|porque|ya\s+que|puesto\s+que|en\s+lugar\s+de|en\s+vez\s+de|"
                         r"parce\s+qu(?:e|')|puisque|au\s+lieu\s+de|sinon)(?!\w))", re.I)
# Words around the command that only say where or how, not which command: dropped. In English, Serbian (Latin and
# Cyrillic), German, Spanish and French, each a whole word or phrase at the end ("Nikad ne pokreći pnpm db:push
# lokalno" is about pnpm db:push). The program itself is never dropped (_strip_fillers): "Never run sam" is sam.
_FILLER_END = re.compile(
    r"\s+(?:(?:in|on|inside|within|across|for|throughout)\s+(?:this|the|our|any)\s+(?:repo(?:sitory)?"
    r"|project|codebase|code\s?base|workspace|folder|directory|machine|checkout)|here|again|"
    r"anymore|any\s?more|ever|directly|manually|by\s+hand|yourself|please|at\s+all|locally|"
    r"on\s+your\s+own"
    # Serbian, Latin
    r"|lokalno|ovde|ovdje|tu|ponovo|opet|vi[šs]e|ikada?|ru[čc]no|sam[ai]?|direktno|molim\s+(?:te|vas)|uop[šs]te|"
    r"u\s+ovom\s+(?:repou|repozitorijumu|projektu|folderu)|na\s+ovoj\s+ma[šs]ini|na\s+ovom\s+ra[čc]unaru"
    # Serbian, Cyrillic
    r"|локално|овде|овдје|ту|поново|опет|више|икада?|ручно|сам[аи]?|директно|молим\s+(?:те|вас)|уопште|"
    r"у\s+овом\s+(?:репоу|репозиторијуму|пројекту|фолдеру)|на\s+овој\s+машини|на\s+овом\s+рачунару"
    # German
    r"|lokal|hier|wieder|nochmal|jemals|manuell|von\s+hand|selbst|direkt|bitte|(?:ü|ue)berhaupt|"
    r"in\s+diesem\s+(?:repo(?:sitory)?|projekt|ordner)|auf\s+dieser\s+maschine|auf\s+diesem\s+rechner"
    # Spanish
    r"|localmente|aqu[íi]|de\s+nuevo|otra\s+vez|nunca\s+m[áa]s|manualmente|a\s+mano|directamente|por\s+favor|"
    r"en\s+este\s+(?:repo(?:sitorio)?|proyecto)|en\s+esta\s+(?:carpeta|m[áa]quina)"
    # French
    r"|localement|ici|encore|[àa]\s+nouveau|de\s+nouveau|manuellement|[àa]\s+la\s+main|directement|"
    r"s'il\s+(?:te|vous)\s+pla[îi]t|dans\s+ce\s+(?:repo|d[ée]p[ôo]t|projet|dossier)|sur\s+cette\s+machine"
    r")$", re.I)
# "to main", "onto develop": the branch or target after a command. The preposition is dropped and the word kept.
_PREPOSITIONS = frozenset(("to", "on", "onto", "into", "against", "towards"))
_SHELL_WORD = re.compile(r"^[\w@%+=:,./*~-]+$")
# Words after a backticked command that are English, not arguments: "Never `rm -rf` anything under public/".
_TAIL_STOP = frozenset("""
    a an the any all anything everything something nothing file files folder folders dir dirs directory directories
    under in inside within into from at of for with by this that these those here there it them its again ever
    anymore please branch branches repo repository project code
""".split())

# Words after the command or path that make the rule hold only sometimes: "without asking me", "on prod",
# "unless the schema changed". In English, Serbian, German, Spanish and French. The fillers of _FILLER_END ("in this
# repo", "here") are none. An option ("--after") is no qualifier.
_QUALIFIER_WORDS = (
    r"without|unless|until|outside|except|other\s+than|only|before|after|while|during|when|whenever|if|"
    r"on\s+prod|on\s+production|to\s+prod|to\s+production|"
    r"in\s+prod|in\s+production|in\s+ci|on\s+ci|in\s+staging|on\s+main|on\s+master|"
    r"bez|osim|samo|pre|posle|van|izvan|"
    r"ohne|au(?:ß|ss)er|nur|vor|nach|au(?:ß|ss)erhalb|"
    r"sin|salvo|excepto|s[óo]lo|antes|despu[ée]s|fuera|"
    r"sans|sauf|seulement|avant|apr[èe]s|hors")
_QUALIFIER = re.compile(r"(?<![\w-])(?:%s)(?![\w-])" % _QUALIFIER_WORDS, re.I)
_QUALIFIER_FIRST = re.compile(r"(?:%s)(?![\w-])" % _QUALIFIER_WORDS, re.I)
_PATH_QUALIFIER = re.compile(r"(?<![\w-])directly(?![\w-])", re.I)  # "Don't edit src/generated/ directly"
_SENTENCE_END = re.compile(r"[.!?](?=\s|$)")
_SCRIPT = re.compile(r"^(?:\.{0,2}/\S+|\S+\.(?:sh|bash|py|js|mjs|ts|rb|pl|php))$")


def _command_in(phrase, run_verb):
    """The command a phrase names ("git stash" from "git stash in this repo"), or None. Words after a command in
    backticks that are shell words (once filler and a preposition are dropped) belong to it: "`git push` to main"
    is "git push main". The words from a qualifier on ("without asking me") are left out: see condition."""
    quoted = re.match(r"`([^`]+)`", phrase)  # where the command goes: "Never edit `dist/`" names no command
    if quoted:
        command = quoted.group(1).strip()
        if not simple_command(command):
            return None
        # A program it can be sure of: "No `console.log` in committed code" names no command.
        if not _program(scopes.simple_commands(command)[0][0], run_verb):
            return None
        return " ".join([command] + _tail_words(phrase[quoted.end():]))
    if "`" in phrase:
        return None
    qualifier = _QUALIFIER.search(phrase)
    if qualifier:
        phrase = phrase[:qualifier.start()]
    words = _strip_fillers(phrase.split(), keep=1)
    if not words or not all(_SHELL_WORD.match(w) for w in words):
        return None
    words = _git_push_verb(words)
    if len(words) >= 3 and words[-2].lower() in _PREPOSITIONS:
        words = words[:-2] + words[-1:]  # "git push --force to main" is "git push --force main"
    if not _program(words[0], run_verb):
        return None
    return " ".join(words)


def _tail_words(tail):
    """The shell words after a backticked command that are its arguments: "main" from " to main", nothing from
    " in this repo", " anything under public/" or " on the shared database"."""
    end = _SENTENCE_END.search(tail)
    tail = tail[:end.start()] if end else tail
    qualifier = _QUALIFIER.search(tail)
    tail = tail[:qualifier.start()] if qualifier else tail
    tail = _TRAILING_VERB.sub("", " " + tail.strip())
    words = _strip_fillers(tail.split())
    if words and words[0].lower() in _PREPOSITIONS:
        words = words[1:]
    if (not words or len(words) > 2 or any(w.lower() in _TAIL_STOP for w in words)
            or not all(_SHELL_WORD.match(w) and w.isascii() for w in words)):
        return []
    return words


def _strip_fillers(words, keep=0):
    """words without the fillers at their end (_FILLER_END), one after another ("pnpm db:push ovde, molim te"), but
    never the first keep words."""
    while len(words) > keep:
        joined = " " + " ".join(words)
        m = _FILLER_END.search(joined)
        if not m:
            break
        left = joined[:m.start()].split()
        if len(left) < keep:
            break
        words = left
    return words


def _program(word, run_verb):
    """word is a program a rule can name: a known one, a script, or one on PATH when run (or the like) led."""
    return bool(word in KNOWN_PROGRAMS or _SCRIPT.match(word) or (run_verb and shutil.which(word)))


def _git_push_verb(words):
    """ "force-push" and "force push" are git push --force; "push" alone is git push, when no other word names a
    program ("Never push docker images" is no git rule)."""
    lower = [w.lower() for w in words]
    if lower[:1] == ["force-push"]:
        return ["git", "push", "--force"] + words[1:]
    if lower[:2] == ["force", "push"]:
        return ["git", "push", "--force"] + words[2:]
    if lower[:1] == ["push"] and not any(w in KNOWN_PROGRAMS for w in words[1:]):
        return ["git"] + words
    return words


def _clause_end(rest):
    """Where the forbidden part of rest ends: the first _CLAUSE_END outside a backticked span, or None."""
    spans = [m.span() for m in re.finditer(r"`[^`]*`", rest)]
    for end in _CLAUSE_END.finditer(rest):
        if not any(a < end.end() and end.start() < b for a, b in spans):
            return end
    return None


def simple_command(command):
    commands = scopes.simple_commands(command)
    return bool(commands) and len(commands) == 1


def _forbidden_part(rec):
    """(the negation match, the words it forbids up to the clause's end) of a never-rule saved with applies
    empty, else None."""
    a = rec["applies"]
    if a["tools"] or a["paths"] or not is_never_rule(rec):
        return None
    body = tidy.body_of(rec["what"])
    negation = tidy._NEGATIVE_START.match(body)
    if not negation:
        return None
    rest = body[negation.end():].strip()
    end = _clause_end(rest)
    if end:
        rest = rest[:end.start()]
    if _GERMAN_FIRST.match(negation.group(0)):
        rest = _GERMAN_END.sub("", rest)  # "Führe nie pnpm db:push aus", "Fass wiki/families nicht an"
    return negation, rest


# A German rule that starts with its verb ends with the negation and the verb's particle: "... nicht an", "... aus".
_GERMAN_FIRST = re.compile(r"(?:%s)(?!\w)" % tidy.GERMAN_FIRST_VERBS, re.I)
_GERMAN_END = re.compile(r"(?:\s+(?:nicht|nie|niemals))?(?:\s+(?:an|aus|auf|mehr))?[\s.!]*$", re.I)


def named_commands(rec):
    """The commands a never-rule saved without applies names in its what, as patterns for scopes._command_match,
    whether or not the rule holds always: ["git stash"] from "Never run git stash in this repo", ["git stash",
    "git reset --hard"] from "Never run `git stash` or `git reset --hard`", ["git push main"] from "Never push to
    main without asking me". Only the forbidden part counts ("Never use npm, use pnpm" names npm), and a phrase that
    names no program it can be sure of gives nothing: under-matching is safe, over-blocking is not. The words left
    after the command stay in the pattern, so "Never git push --force to main" (the preposition dropped: "git push
    --force main") never matches a force-push to another branch."""
    forbidden = _forbidden_part(rec)
    if not forbidden:
        return []
    negation, rest = forbidden
    # A French negation holds its verb: "N'exécute jamais ...".
    negation_runs = any(re.fullmatch(_RUN_VERB, w, re.I) for w in re.split(r"[\s']+", negation.group(0)))
    found = []
    for alternative in re.split(r"\s+(?:or|and|nor)\s+", rest):
        verb = _LEAD_VERB.match(alternative.strip())
        phrase = alternative.strip()[verb.end():].strip()
        verbs = [verb.group(1)]
        trailing = _TRAILING_VERB.search(phrase)
        if trailing and not verb.group(1):
            phrase, verbs = phrase[:trailing.start()], [trailing.group(1)]
        runs = negation_runs or any(v and re.fullmatch(_RUN_VERB, v, re.I) for v in verbs)
        command = _command_in(phrase, runs)
        if command and command not in found:
            found.append(command)
    return found


def implied_commands(rec):
    """The commands a breach of this never-rule saved without applies is counted on (named_commands), and none
    for a rule with a condition (condition): "Never push to main without asking me" holds only sometimes, and the
    plugin cannot tell when. A rule about code (is_code_rule) names no command, so it gives none either."""
    named = named_commands(rec)
    return [] if not named or condition(rec) else named


def _outside_spans(pattern, text):
    """The first match of pattern in text that is not inside a backticked span, or None."""
    spans = [m.span() for m in re.finditer(r"`[^`]*`", text)]
    return next((m for m in pattern.finditer(text) if not any(a < m.end() and m.start() < b for a, b in spans)),
                None)


def condition(rec, root=None):
    """The qualifier of a never-rule that names a command or path, as written ("without asking me", "unless the
    schema changed", "on prod", "directly" for a path), or "" for a rule that holds always. It is looked for in the
    words after the command or path the rule forbids, to the end of its sentence; the clause the forbidden part
    ends at counts only through its first word ("unless", "while", ", except ..."), so a reason after it ("because
    ... before") does not."""
    forbidden = _forbidden_part(rec)
    if not forbidden:
        return ""
    negation, part = forbidden
    if named_commands(rec):
        names = "command"
    elif _named_paths(rec, root):
        names = "path"
    else:
        return ""
    rest = tidy.body_of(rec["what"])[negation.end():].strip()
    spans = list(re.finditer(r"`[^`]*`", part))
    if spans:
        start = spans[-1].end()
    elif names == "path":
        start = path_words(part, root)[-1][0].end()
    else:  # a command without backticks: from its first word on
        lead = _LEAD_VERB.match(part)
        first = re.match(r"\s*\S+", part[lead.end():])
        start = lead.end() + (first.end() if first else 0)
    after = rest[start:]
    sentence_end = _outside_spans(_SENTENCE_END, after)
    if sentence_end:
        after = after[:sentence_end.start()]
    end = _clause_end(after)
    head, tail = (after[:end.start()], after[end.start():]) if end else (after, "")
    tail = re.sub(r"^[\s,;:()\u2014-]+", "", tail)
    found = _QUALIFIER.search(head)
    if found:
        return _phrase(after[found.start():])
    if _QUALIFIER_FIRST.match(tail):
        return _phrase(tail)
    if names == "path":
        found = _PATH_QUALIFIER.search(head)
        if found:
            return _phrase(after[found.start():])
        if _PATH_QUALIFIER.match(tail):
            return _phrase(tail)
    return ""


def _phrase(text):
    return " ".join(text.split()).strip(" .,;:!?")


# Files a rule names by name alone, with no dot or slash to show it is one.
KNOWN_FILENAMES = frozenset("""
    Makefile makefile GNUmakefile Dockerfile Containerfile Procfile Gemfile Rakefile Jenkinsfile Vagrantfile Brewfile
    Pipfile Justfile justfile LICENSE LICENCE COPYING CODEOWNERS
""".split())
# The words after which a word is where a rule points: "under public", "in wiki", "to .env", and the same in
# Serbian, German, Spanish and French; and after a verb of a rule about files in those languages ("Не дирај wiki").
_PLACE_WORDS = frozenset(("under", "in", "inside", "within", "into", "to",
                          "u", "у", "unter", "im", "en", "dans", "sous", "bajo", "à"))
_EDIT_VERB = re.compile(r"(?:%s)$" % tidy.FOREIGN_EDIT_VERBS, re.I)
_FILENAME = re.compile(r"^\.?[\w-]+(?:\.[\w-]+)*\.[A-Za-z0-9]+$|^\.[\w-]+$")
_GLOB_CHARS = re.compile(r"[*?\[]")


def implied_paths(rec, root=None):
    """The globs a never-rule saved without applies points at in its what, as applies.paths would hold them:
    "public/photos/**" from "Never edit anything under public/photos by hand", ".env" from "Never write to .env".
    A word is a path when it holds a "/", looks like a file name (".env", "schema.prisma", "Makefile") or comes
    after under, in, inside, within, into or to; and it is one only when it is in the project (root, by default
    store.project_root()): a folder gives "<folder>/**", a file itself. So a sentence about a path elsewhere, or
    about no path at all ("Never run tests in parallel"), never matches a call. A rule that names a command is
    about that command (implied_commands), not about the places it mentions. A rule with a condition gives
    nothing ("Never edit src/generated/ directly": see condition), and so does a rule about code ("Never read
    `wiki/` with `fs` in a loader": is_code_rule): Claude reading wiki/ breaks nothing."""
    found = _named_paths(rec, root)
    return [] if not found or condition(rec, root) or is_code_rule(rec, root) else found


def _named_paths(rec, root=None):
    """The globs of implied_paths, whether or not the rule holds always."""
    forbidden = _forbidden_part(rec)
    if not forbidden or named_commands(rec):
        return []
    found = []
    for _, glob in path_words(forbidden[1], root):
        if glob not in found:
            found.append(glob)
    return found


def path_words(text, root=None):
    """[(the word's re match in text, its glob)] for each word of text that is a path in the project (see
    implied_paths)."""
    root = os.path.realpath(root or store.project_root())
    words = list(re.finditer(r"\S+", text))
    found = []
    for i, m in enumerate(words):
        raw = m.group(0)
        word = re.sub(r"^\./", "", raw.strip("`'\"“”‘’()[]{}<>,;:!?").rstrip(".")).rstrip("/")
        before = words[i - 1].group(0).lower() if i > 0 else ""
        after_place = before in _PLACE_WORDS or bool(_EDIT_VERB.match(before))
        if not word or not ("/" in raw or _FILENAME.match(word) or word in KNOWN_FILENAMES or after_place):
            continue
        glob = _project_glob(root, word)
        if glob:
            found.append((m, glob))
    return found


def absent_paths(rec, root=None):
    """The paths a never-rule names that are not in the project yet: "public/photos/admin" from "Never edit
    anything under public/photos/admin" saved while that folder is absent. implied_paths reads the project at each
    call, so the rule is enforced once the path exists. A word counts when it holds a "/" or looks like a file name,
    or when it comes after under, in, into... in a rule that says what is done to it (an edit verb): "Never run
    tests in parallel" names no path. [] for a rule that names a command, has a condition or is about code."""
    import written  # written imports enforce: imported here, when it is needed
    forbidden = _forbidden_part(rec)
    if not forbidden or named_commands(rec) or condition(rec, root) or is_code_rule(rec, root):
        return []
    negation, text = forbidden
    edits = bool(written._EDIT_VERB.search(text) or written._FOREIGN_EDIT_VERB.search(negation.group(0) + " " + text))
    root = os.path.realpath(root or store.project_root())
    words = list(re.finditer(r"\S+", text))
    found = []
    for i, m in enumerate(words):
        raw = m.group(0)
        word = re.sub(r"^\./", "", raw.strip("`'\"“”‘’()[]{}<>,;:!?").rstrip(".")).rstrip("/")
        before = words[i - 1].group(0).lower() if i > 0 else ""
        after_place = edits and (before in _PLACE_WORDS or bool(_EDIT_VERB.match(before)))
        if not word or _GLOB_CHARS.search(word) or os.path.isabs(word) or word.startswith("~"):
            continue
        if not ("/" in raw or _FILENAME.match(word) or word in KNOWN_FILENAMES or after_place):
            continue
        full = os.path.realpath(os.path.join(root, word))
        if full == root or not full.startswith(root + os.sep) or os.path.exists(full):
            continue
        if word not in found:
            found.append(word)
    return found


def _project_glob(root, word):
    """word as a glob in the project at root: "<folder>/**" for a folder, the path for a file, the word itself for
    a glob whose fixed folder is in the project; None for anything outside it or not there."""
    if os.path.isabs(word) or word.startswith("~"):
        return None
    fixed = word
    if _GLOB_CHARS.search(word):
        fixed = word[:_GLOB_CHARS.search(word).start()].rsplit("/", 1)[0] if "/" in word else ""
        if not fixed:
            return None
    full = os.path.realpath(os.path.join(root, fixed))
    if full == root or not full.startswith(root + os.sep):
        return None
    rel = os.path.relpath(full, root).replace(os.sep, "/")
    if _GLOB_CHARS.search(word):
        return word if os.path.isdir(full) else None
    if os.path.isdir(full):
        return rel + "/**"
    if os.path.isfile(full):
        return rel
    return None


def _implied_path_match(rec, tool_name, tool_input, rel_paths, root, cwd):
    globs = implied_paths(rec, root)
    paths = paths_it_touches(rec, tool_name, tool_input, rel_paths, root, cwd) if globs else []
    return any(scopes.glob_match(g, p) for g in globs for p in paths)


def _says_read(rec):
    return bool(re.search(r"\b(?:read|open|cat|look)\b", rec["what"], re.I))


def _may_touch_paths(rec, tool_name):
    """A rule about paths is about changing those files: only the write tools break it, and Read when its what
    says read. (Bash: see bash_paths.)"""
    return tool_name in WRITE_TOOLS or (tool_name == "Read" and _says_read(rec))


def bash_paths(rec, tool_input, rel_paths, root=None, cwd=None):
    """The paths a Bash call touches for a rule about paths: the files it writes (scopes.written_paths_in_command:
    sed -i, > and >>, tee, cp, mv, rm, touch...), and, when the rule's what says read, every path it names too."""
    written = scopes.written_paths_in_command((tool_input or {}).get("command"), root or store.project_root(), cwd)
    return written + [p for p in rel_paths if p not in written] if _says_read(rec) else written


def paths_it_touches(rec, tool_name, tool_input, rel_paths, root=None, cwd=None):
    """The paths of this call that a rule about paths is about: what a Bash call writes (bash_paths), the file of a
    write tool, the file of a Read when the rule says read; [] for any other call."""
    if tool_name == "Bash":
        return bash_paths(rec, tool_input, rel_paths, root, cwd)
    return list(rel_paths) if _may_touch_paths(rec, tool_name) else []


_FORCE_GLOB = re.compile(r"(?<!\S)--force\*(?!\S)")


def _implied_match(rec, tool_name, tool_input, root=None):
    command = (tool_input or {}).get("command")
    if tool_name != "Bash" or not isinstance(command, str):
        return False
    # "--force" said is any git force: --force-with-lease and --force-if-includes too.
    patterns = [re.sub(r"(?<!\S)--force(?!\S)", "--force*", p) for p in implied_commands(rec)]
    # -f is the same flag: "-f*" takes "-f" and short options bundled after it ("-fu").
    patterns += [_FORCE_GLOB.sub("-f*", p) for p in patterns if _FORCE_GLOB.search(p)]
    return any(scopes._command_match(p, command, root) for p in patterns)


# Words that say a rule is about the project's code, not about Claude's own tool calls: "Never read `wiki/` with
# `fs` in a loader" is about the app's loader, and Claude reading wiki/ breaks nothing.
_CODE_WORDS = re.compile(r"(?<![\w-])(?:loader|component|hook|route|handler|middleware|server-side|client-side|"
                         r"at\s+runtime|in\s+code|from\s+code|in\s+the\s+app|in\s+components|in\s+a\s+loop|"
                         r"with\s+fs|via\s+fs|with\s+require|with\s+import|synchronously)(?![\w-])", re.I)
# Where the words right after the forbidden part stop: the end of the sentence (_SENTENCE_END), or a reason
# ("because the hook ...").
_REASON = re.compile(r"(?<!\w)(?:because|since|as\s+it|as\s+they|so\s+that|jer|zato|weil|denn|porque|ya\s+que|"
                     r"parce\s+qu|puisque)(?!\w)", re.I)
# Task words too general to bring a rule back on: "in code", "in the app".
_GENERAL_CODE_WORDS = frozenset(("code", "app"))


def _code_text(rec):
    """The forbidden part of a never-rule and the words right after it: from the negation to the end of its
    sentence, a reason left out. None for a rule that forbids nothing."""
    body = tidy.body_of(rec["what"])
    negation = tidy._NEGATIVE_START.match(body)
    if not negation:
        return None
    rest = body[negation.end():]
    for pattern in (_SENTENCE_END, _REASON):
        end = _outside_spans(pattern, rest)
        if end:
            rest = rest[:end.start()]
    return rest


def _code_spans(text, root):
    """The backticked words of text that are neither a command nor a path: `fs`, `require`, `console.log`."""
    found = []
    for m in re.finditer(r"`([^`]*)`", text):
        span = m.group(1).strip()
        if not span or "/" in span or _GLOB_CHARS.search(span) or span.startswith(".") or span in KNOWN_FILENAMES:
            continue
        if _program(span.split()[0], False) or _project_glob(root, span):
            continue
        found.append(span)
    return found


def _code_words(text):
    """The words of text, outside backticks and paths, that name a code mechanism (_CODE_WORDS)."""
    plain = " ".join(w for w in re.sub(r"`[^`]*`", " ", text).split() if "/" not in w)
    return [" ".join(m.group(0).split()) for m in _CODE_WORDS.finditer(plain)]


def is_code_rule(rec, root=None):
    """True for a never-rule about the project's code rather than Claude's own tool calls: its forbidden part or the
    words right after it hold a backticked word that is neither a command nor a project path (`fs`, `require`,
    `import`, `console.log`, `any`), or a word like loader, component, hook, route, handler, middleware,
    server-side, at runtime, in code, in a loop, with fs, synchronously. A rule with applies.tools, or one that
    names a command (named_commands, a condition or not: "Never push to main without asking me"), is about calls. A code rule is never matched against a call: it reminds, on prompts that name
    its words (code_rule_words), and never counts a breach or blocks."""
    if not is_never_rule(rec) or rec["applies"]["tools"] or named_commands(rec):
        return False
    text = _code_text(rec)
    if not text:
        return False
    root = os.path.realpath(root or store.project_root())
    return bool(_code_spans(text, root) or _code_words(text))


def code_rule_words(rec, root=None):
    """Task words for a code rule: the folders and files it names, then its code words ("wiki" and "loader" from
    "Never read `wiki/` with `fs` in a loader."). Words under three letters and too general ones are left out."""
    text = _code_text(rec) or ""
    root = os.path.realpath(root or store.project_root())
    words = [os.path.basename(glob[:-3] if glob.endswith("/**") else glob) for _, glob in path_words(text, root)]
    words += _code_spans(text, root) + [w.split()[-1] for w in _code_words(text)]
    found = []
    for word in words:
        word = word.lower()
        if len(word) >= 3 and word not in _GENERAL_CODE_WORDS and word not in found:
            found.append(word)
    return found


def action_matches(rec, tool_name, tool_input, rel_paths, root=None, cwd=None):
    """root is the project, for implied_paths and the files a Bash call writes: by default store.project_root().
    cwd is where a Bash call runs, for its relative paths. A rule about code (is_code_rule) matches no call."""
    if is_code_rule(rec, root):
        return False
    a = rec["applies"]
    if not (a["tools"] or a["paths"]):
        return (_implied_match(rec, tool_name, tool_input, root)
                or _implied_path_match(rec, tool_name, tool_input, rel_paths, root, cwd))
    if a["paths"] and not a["tools"]:
        rel_paths = paths_it_touches(rec, tool_name, tool_input, rel_paths, root, cwd)
        if not rel_paths:
            return False
    matched, _ = scopes.tool_call_matches(rec, tool_name, tool_input, rel_paths, root)
    return matched


def summary(tool_name, tool_input, root):
    tool_input = tool_input or {}
    if isinstance(tool_input.get("command"), str):
        return "`%s`" % store._one_line(tool_input["command"], 160)
    for key in ("file_path", "notebook_path", "path"):
        path = tool_input.get(key)
        if isinstance(path, str) and path:
            return scopes.relative_path(path, root) or path
    return ""


def _call(hook_input):
    root = store.project_root(hook_input)
    tool_name, tool_input = hook_input.get("tool_name"), hook_input.get("tool_input") or {}
    rel_paths = scopes.paths_in_tool_input(tool_name, tool_input, root, hook_input.get("cwd"))
    return root, tool_name, tool_input, rel_paths, hook_input.get("cwd")


def breaches(hook_input):
    """After a call went through: record a breach for every active never-rule it matched. Returns the records
    as updated (their breaches and enforce after counting)."""
    if hook_input.get("hook_event_name") not in (None, "PostToolUse"):
        return []  # PostToolUseFailure: it didn't go through
    root, tool_name, tool_input, rel_paths, cwd = _call(hook_input)
    broken = [r for r in store.load_records(root, status="active")
              if is_never_rule(r) and action_matches(r, tool_name, tool_input, rel_paths, root, cwd)]
    action = "%s %s" % (tool_name, summary(tool_name, tool_input, root))
    return [store.record_breach(root, r["id"], hook_input.get("session_id"), action) for r in broken]


def blocking(hook_input):
    """Before a call: the active records with enforce block that it matches. A line imported from CLAUDE.md
    (written.py) never denies a Read: reading is how Claude checks a rule, and blocking it hides the project."""
    root, tool_name, tool_input, rel_paths, cwd = _call(hook_input)
    return [r for r in store.load_records(root, status="active")
            if r["enforce"] == "block" and not (tool_name == "Read" and r["id"].startswith(store.WRITTEN_PREFIX))
            and action_matches(r, tool_name, tool_input, rel_paths, root, cwd)]


def deny_reason(records):
    parts = []
    for rec in records:
        src = rec["source"]
        text = 'never-say-it-twice blocked this: it breaks the project rule %s: "%s".' % (rec["id"], rec["what"])
        written_in = re.match(r"^written in (.+)$", rec["why"]) if rec["id"].startswith(store.WRITTEN_PREFIX) else None
        if written_in:  # a never-line the person wrote in CLAUDE.md (written.py): quote it where it stands
            text += ' The person wrote it in %s: "%s".' % (written_in.group(1), store._one_line(src["said"], 300))
        elif rec["why"]:
            text += " Why: %s." % rec["why"].rstrip(".")
        if src["said"] and not written_in:
            text += ' Said by the %s on %s: "%s".' % (src["who"], src["when"][:10] or "an earlier day",
                                                       store._one_line(src["said"], 300))
        if rec["breaches"]:
            text += " It was broken %d time%s before, so it now blocks instead of reminding." % (
                rec["breaches"], "" if rec["breaches"] == 1 else "s")
        parts.append(text)
    ids = " ".join(r["id"] for r in records)
    parts.append("Do it another way that keeps the rule, or tell the person why it can't be kept. If they decide the "
                 "rule is wrong, they can run /never-say-it-twice:unblock %s." % ids)
    return " ".join(parts)


def breach_note(records, said_by_person=False):
    """The note for Claude about each breach just counted. said_by_person: counted because the person said the rule
    was broken (prompt_submit.py), not because a call matched."""
    if said_by_person:
        lines = []
        for rec in records:
            line = ('never-say-it-twice: the person says the rule %s ("%s") was broken, so that is counted as a breach'
                    % (rec["id"], rec["what"]))
            if rec["enforce"] == "block":
                line += " (%d times now). From now on the plugin blocks it." % rec["breaches"]
            else:
                line += ". Breach %d of %d: one more and the plugin blocks it." % (rec["breaches"], store.BLOCK_AT)
            lines.append(line + " Own the mistake, and keep the rule from here on.")
        return "\n".join(lines)
    lines = []
    for rec in records:
        if rec["enforce"] == "block":
            lines.append('never-say-it-twice: that broke the rule %s ("%s") again (%d times now). From now on the '
                         "plugin blocks it. Tell the person it happened." % (rec["id"], rec["what"], rec["breaches"]))
        else:
            lines.append('never-say-it-twice: that broke the rule %s ("%s"). Breach %d of %d: one more and the plugin '
                         "blocks it. Tell the person it happened." % (rec["id"], rec["what"], rec["breaches"],
                                                                     store.BLOCK_AT))
    return "\n".join(lines)



def _and(words):
    return words[0] if len(words) == 1 else "%s and %s" % (", ".join(words[:-1]), words[-1])


def enforced_on(rec, root=None):
    """One line for whoever saved rec: what a breach of this never-rule is counted on (every spelling of a package
    script: scopes.spellings), that it has a condition and so is only reminded, or that nothing can be counted.
    "" for a rule that forbids nothing. root is the project, for implied_paths and package.json."""
    if not is_never_rule(rec):
        return ""
    if is_code_rule(rec, root):
        return ("note: this is a rule about code, not about the calls Claude makes: it comes back on prompts that name "
                "its words (%s), and a breach is never counted or blocked."
                % (", ".join(code_rule_words(rec, root)) or "none"))
    a = rec["applies"]
    if a["tools"] or a["paths"]:
        return "breaches are counted on: %s" % ", ".join(a["tools"] + a["paths"])
    qualifier = condition(rec, root)
    if qualifier:
        tasks = store.implied_tasks(rec)
        where = "reminded on every prompt about %s" % _and(tasks) if tasks else "reminded at every session start"
        return "%s; not enforced automatically, the rule has a condition ('%s')" % (where, qualifier)
    implied = implied_commands(rec)
    if implied:
        return "breaches are counted on: %s (from its what)" % ", ".join(
            "Bash " + ", ".join("`%s`" % s for s in scopes.spellings(c, root)) for c in implied)
    paths = implied_paths(rec, root)
    if paths:
        return "breaches are counted on: %s (from its what)" % ", ".join(paths)
    absent = absent_paths(rec, root)
    if absent:
        return "enforced once %s exist%s (nothing there now)" % (_and(absent), "s" if len(absent) == 1 else "")
    return ("note: this never-rule names no command or path the plugin can match, so a breach can't be counted and it "
            "will never block. To have it enforced, put the command in backticks in what (Never run `git stash`).")


def _tools_shown(tools):
    """["Bash:git push --force*", "Bash:git push -f*", "Edit"] as "Bash `git push --force*`, `git push -f*`, Edit"."""
    out, last = [], None
    for pattern in tools:
        name, sep, rest = pattern.partition(":")
        name, rest = name.strip(), rest.strip()
        if not sep or not rest:
            out.append(name)
            last = None
        else:
            out.append(("`%s`" if name == last else "%s `%%s`" % name) % rest)
            last = name
    return ", ".join(out)


def enforced_on_short(rec, root=None):
    """What session start says after "enforced on: " for a never-rule: the commands or paths a breach is counted
    on, or in a few words why none. The long form, for whoever saved it, is enforced_on."""
    if not is_never_rule(rec):
        return ""
    if is_code_rule(rec, root):
        return "nothing: a rule about code, shown on prompts that name its words"
    a = rec["applies"]
    if a["tools"] or a["paths"]:
        return ", ".join(p for p in (_tools_shown(a["tools"]), ", ".join(a["paths"])) if p)
    qualifier = condition(rec, root)
    if qualifier:
        return "nothing automatically: it has a condition ('%s'), so it is only reminded" % qualifier
    implied = implied_commands(rec)
    if implied:
        return ", ".join("Bash " + ", ".join("`%s`" % s for s in scopes.spellings(c, root)) for c in implied)
    paths = implied_paths(rec, root)
    if paths:
        return ", ".join(paths)
    absent = absent_paths(rec, root)
    if absent:
        return "%s, once %s (nothing there now)" % (", ".join(absent), "it exists" if len(absent) == 1 else "they exist")
    return "nothing the plugin can match (no command or path in backticks in what)"


# The articles and words after "to" / "on" that name no branch or target: "to the main branch" is main, "on your
# own" and "into this repo" are none.
_TARGET_PREPOSITION = re.compile(r"(?<![\w-])(?:to|on|onto|into|against)\s+((?:(?:the|a|an)\s+)?`?[^\s`]+`?)",
                                 re.I)
_NOT_A_TARGET = _TAIL_STOP | frozenset("my your our their his her me us you them prod production".split())


def target_words(rec):
    """The branch or target words a never-rule's forbidden part names after to / on / onto / into / against:
    ["main"] from "Never force-push to main in this repo", from "... to `main`" and from "... to the main
    branch"; none from "Never run `pnpm db:push`" or "... on your own"."""
    if not is_never_rule(rec):
        return []
    body = tidy.body_of(rec["what"])
    negation = tidy._NEGATIVE_START.match(body)
    if not negation:
        return []
    rest = body[negation.end():].strip()
    end = _clause_end(rest)
    rest = rest[:end.start()] if end else rest
    sentence = _SENTENCE_END.search(rest)
    rest = rest[:sentence.start()] if sentence else rest
    words = []
    for match in _TARGET_PREPOSITION.finditer(rest):
        word = match.group(1).split()[-1].strip("`")
        if (_SHELL_WORD.match(word) and word.isascii() and word.lower() not in _NOT_A_TARGET
                and not word.startswith("-") and word not in words):
            words.append(word)
    return words


def narrow_to_what(rec):
    """Narrow the Bash patterns of a never-rule that are broader than its sentence: "Never force-push to main" saved
    with "Bash:git push --force*" becomes "Bash:git push --force* main". Only target words (target_words), and only
    when no Bash pattern has one already. Changes rec; returns the new patterns, or [] when nothing changed."""
    tools = rec["applies"]["tools"]
    bash = [p for p in tools if p.partition(":")[0].strip() == "Bash" and p.partition(":")[2].strip()]
    targets = target_words(rec)
    if not bash or not targets:
        return []
    has = lambda pattern, word: re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(word), pattern.partition(":")[2])
    if any(has(p, w) for p in bash for w in targets):
        return []
    out, narrowed = [], []
    for pattern in tools:
        if pattern not in bash:
            out.append(pattern)
            continue
        for word in targets:
            new = "%s %s" % (pattern.rstrip(), word)
            out.append(new)
            narrowed.append(new)
    rec["applies"]["tools"] = out
    return narrowed
