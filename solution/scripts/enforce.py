"""Stop a rule being broken again: count breaches of "never" / "don't" rules, and block once they keep happening.

    is_never_rule(rec)                      the rule forbids something ("Never git push --force", "Don't edit dist/")
    action_matches(rec, tool, input, paths) the tool call is what the rule's applies.tools / applies.paths describe
    summary(tool, input, root)              a short, scrubbed description of the call, for log.md
    breaches(hook_input)                    PostToolUse: count each never-rule this completed call broke
    blocking(hook_input)                    PreToolUse: the records with enforce "block" this call would break

Matching is code, never a judgment call: the command pattern is matched word by word (scopes._command_match,
quote-aware, with options between the program and its subcommand passed over, so "git -C . stash" is
"git stash"), paths by glob (scopes.glob_match). A rule scoped only to paths is about changing those files, so
only Write, Edit, MultiEdit and NotebookEdit can break it (and Read, when the rule's what says "read").
A never-rule with neither applies.tools nor applies.paths (as the Stop hook and /remember save most of them) is
matched on the command its what names (implied_commands): "Never run git stash in this repo" is Bash `git stash`.
It is not made scoped for that, so it is still shown at every session start.
"""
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
    systemctl killall pkill dd mkfs truncate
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
# Words around the command that only say where or how, not which command: dropped.
_FILLER_END = re.compile(r"\s+(?:(?:in|on|inside|within|across|for|throughout)\s+(?:this|the|our|any)\s+(?:repo(?:sitory)?"
                         r"|project|codebase|code\s?base|workspace|folder|directory|machine|checkout)|here|again|"
                         r"anymore|any\s?more|ever|directly|manually|by\s+hand|yourself|please|at\s+all|locally|"
                         r"on\s+your\s+own)$", re.I)
# "to main", "onto develop": the branch or target after a command. The preposition is dropped and the word kept.
_PREPOSITIONS = frozenset(("to", "on", "onto", "into", "against", "towards"))
_SHELL_WORD = re.compile(r"^[\w@%+=:,./*~-]+$")
_SCRIPT = re.compile(r"^(?:\.{0,2}/\S+|\S+\.(?:sh|bash|py|js|mjs|ts|rb|pl|php))$")


def _command_in(phrase, run_verb):
    """The command a phrase names ("git stash" from "git stash in this repo"), or None."""
    quoted = re.findall(r"`([^`]+)`", phrase)
    if quoted:
        command = quoted[0].strip()
        return command if simple_command(command) else None
    words = phrase.split()
    while words and _FILLER_END.search(" " + " ".join(words)):
        words = _FILLER_END.sub("", " " + " ".join(words)).split()
    if not words or not all(_SHELL_WORD.match(w) for w in words):
        return None
    words = _git_push_verb(words)
    if len(words) >= 3 and words[-2].lower() in _PREPOSITIONS:
        words = words[:-2] + words[-1:]  # "git push --force to main" is "git push --force main"
    program = words[0]
    if not (program in KNOWN_PROGRAMS or _SCRIPT.match(program) or (run_verb and shutil.which(program))):
        return None
    return " ".join(words)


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


def implied_commands(rec):
    """The commands a never-rule saved without applies names in its what, as patterns for scopes._command_match:
    ["git stash"] from "Never run git stash in this repo", ["git stash", "git reset --hard"] from "Never run
    `git stash` or `git reset --hard`". Only the forbidden part counts ("Never use npm, use pnpm" names npm), and
    a phrase that names no program it can be sure of gives nothing: under-matching is safe, over-blocking is not.
    The words left after the command stay in the pattern, so "Never git push --force to main" (the preposition
    dropped: "git push --force main") never matches a force-push to another branch."""
    a = rec["applies"]
    if a["tools"] or a["paths"] or not is_never_rule(rec):
        return []
    body = tidy.body_of(rec["what"])
    negation = tidy._NEGATIVE_START.match(body)
    if not negation:
        return []
    rest = body[negation.end():].strip()
    end = _clause_end(rest)
    if end:
        rest = rest[:end.start()]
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


def _implied_match(rec, tool_name, tool_input):
    command = (tool_input or {}).get("command")
    if tool_name != "Bash" or not isinstance(command, str):
        return False
    # "--force" said is any git force: --force-with-lease and --force-if-includes too.
    patterns = [re.sub(r"(?<!\S)--force(?!\S)", "--force*", p) for p in implied_commands(rec)]
    return any(scopes._command_match(p, command) for p in patterns)


def action_matches(rec, tool_name, tool_input, rel_paths):
    a = rec["applies"]
    if not (a["tools"] or a["paths"]):
        return _implied_match(rec, tool_name, tool_input)
    if a["paths"] and not a["tools"]:
        reads = re.search(r"\b(?:read|open|cat|look)\b", rec["what"], re.I)
        if tool_name not in WRITE_TOOLS and not (tool_name == "Read" and reads):
            return False
    matched, _ = scopes.tool_call_matches(rec, tool_name, tool_input, rel_paths)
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
    return root, tool_name, tool_input, rel_paths


def breaches(hook_input):
    """After a call went through: record a breach for every active never-rule it matched. Returns the records
    as updated (their breaches and enforce after counting)."""
    if hook_input.get("hook_event_name") not in (None, "PostToolUse"):
        return []  # PostToolUseFailure: it didn't go through
    root, tool_name, tool_input, rel_paths = _call(hook_input)
    broken = [r for r in store.load_records(root, status="active")
              if is_never_rule(r) and action_matches(r, tool_name, tool_input, rel_paths)]
    action = "%s %s" % (tool_name, summary(tool_name, tool_input, root))
    return [store.record_breach(root, r["id"], hook_input.get("session_id"), action) for r in broken]


def blocking(hook_input):
    """Before a call: the active records with enforce block that it matches."""
    root, tool_name, tool_input, rel_paths = _call(hook_input)
    return [r for r in store.load_records(root, status="active")
            if r["enforce"] == "block" and action_matches(r, tool_name, tool_input, rel_paths)]


def deny_reason(records):
    parts = []
    for rec in records:
        src = rec["source"]
        text = 'never-say-it-twice blocked this: it breaks the project rule %s: "%s".' % (rec["id"], rec["what"])
        if rec["why"]:
            text += " Why: %s." % rec["why"].rstrip(".")
        if src["said"]:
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


def breach_note(records):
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



def enforced_on(rec):
    """One line for whoever saved rec: what a breach of this never-rule is counted on, or that nothing can be.
    "" for a rule that forbids nothing."""
    if not is_never_rule(rec):
        return ""
    a = rec["applies"]
    if a["tools"] or a["paths"]:
        return "breaches are counted on: %s" % ", ".join(a["tools"] + a["paths"])
    implied = implied_commands(rec)
    if implied:
        return "breaches are counted on: %s (from its what)" % ", ".join("Bash `%s`" % c for c in implied)
    return ("note: this never-rule names no command or path the plugin can match, so a breach can't be counted and it "
            "will never block. To have it enforced, put the command in backticks in what (Never run `git stash`).")
