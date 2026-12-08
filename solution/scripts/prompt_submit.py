#!/usr/bin/env python3
"""UserPromptSubmit hook: add a short standing instruction to the context. When the person states a decision,
preference, rule or the reason behind one, Claude saves a record in .claude/memory/records/ by piping the record
template printed here (time, session and a fresh id already filled in) into scripts/remember.py.

It also brings back records whose applies.tasks words appear in the prompt, once per session.

When the person says a never-rule was broken ("you used npm again", "I told you we use pnpm", "how many times do I
have to say"), that counts as a breach of the rule, as a matched tool call does (counted_correction), so the rule
blocks at two. The prompt must hold a correction cue and fit one never-rule better than any other: at least two
topic words shared, or one when no other never-rule shares any. A prompt that fits none, or two equally, counts
nothing and says nothing. Restating a decision ("We agreed today: prices are cents") is no correction unless
someone is blamed, and a question is none unless it says "told you" or "how many times". Each act counts once: when
a breach of that rule was already counted this session since the person's previous prompt (a call PostToolUse
counted, or the previous prompt's own correction), the correction adds nothing and Claude is told so. Where each
prompt came is kept as the size log.md had then, in .claude/memory/.prompts/<session> (git-ignored)."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import capture  # noqa: E402
import enforce  # noqa: E402
import hooklib  # noqa: E402
import scopes  # noqa: E402
import store  # noqa: E402
from scrub import scrub  # noqa: E402

INSTRUCTION = (
    "never-say-it-twice: if this message states a decision, preference, rule or fact about how this project works, "
    "or the reason behind one, save it before you answer, one record per decision, by running the Bash command "
    "below with the <...> parts filled in. Keep its shape (nothing before or after it) so it runs without a "
    "permission prompt; it writes .claude/memory/records/<id>.md. source.who is person and source.said is their "
    "exact words (leave out any secret); what is the decision in one line; why is their reason. This holds in any "
    "language: a decision written in Serbian, German, Spanish, French or any other language is still a decision; "
    "keep source.said exactly as written, and write what and why in the language they used. If they gave no "
    "reason, still save it, then ask for the reason in one short question and save it again with why filled in "
    "(same id). Do not record your own suggestions. If it changes something already in the memory, save the new "
    "record: the plugin marks the old one superseded (or name it with --supersedes <old id> after remember.py); "
    "a rule that blocks stays until the person runs /never-say-it-twice:unblock or retire. "
    "When something failed and you then found out how this project really works (a different command, a config "
    "it needed, a step that must come first), save that too, as kind failure: what is the way that works, why is "
    "the error and its cause, source.who is claude, source.said is the key error line, and applies.tools is the "
    'failing command pattern (like "Bash:npm test*") so it comes back before the same mistake.'
)


CLAUDE_MD_WORDS = re.compile(r"claude\.md|\bpermanent(?:ly)?\b|\bfor good\b|\bstanding (?:rule|instruction)|"
                             r"\bproject instructions\b", re.I)


def claude_md_instruction():
    """Said only when the prompt is about CLAUDE.md or making a rule permanent."""
    return ("never-say-it-twice: to put a rule in CLAUDE.md, first find the line it replaces by running this (the "
            "new line in place of <...>):\n" + 'python3 "%s" --propose <<\'LINE\'\n<the new line>\nLINE\n'
            % os.path.join(hooklib.plugin_root(), "scripts", "tidy.py") +
            "Show the person what it proposes, quoting the exact old line and the new one, and edit CLAUDE.md only "
            "once they accept: replace the line it contradicts, never add a second line that says otherwise.")


# The person saying a rule was broken, in English, Serbian (Latin, Cyrillic), German, Spanish and French: "I told
# you", "how many times", or "stop <doing it>".
_TOLD = (r"i\s+told\s+you|how\s+many\s+times|rekao\s+sam\s+ti|rekla\s+sam\s+ti|"
         r"рекао\s+сам\s+ти|рекла\s+сам\s+ти|"
         r"ich\s+hab(?:e|')?\s+(?:dir|euch)\s+(?:doch\s+)?(?:\S+\s+){0,4}gesagt|te\s+(?:lo\s+)?dije|os\s+dije|"
         r"je\s+(?:te\s+l'|t'|vous\s+)ai\s+dit")
TOLD_CUE = re.compile(r"(?<!\w)(?:%s)(?!\w)" % _TOLD, re.I)
CORRECTION_CUE = re.compile(r"(?<!\w)(?:%s|stop\s+\w+ing)(?!\w)" % _TOLD, re.I)
# Restating what was said or agreed: "We agreed today: prices are cents", "As we said, ...". It corrects nothing on
# its own; only with someone to blame ("... and you did it again", "!").
RESTATED_CUE = re.compile(
    r"(?<!\w)(?:i\s+(?:'ve|have)?\s*said|we\s+(?:agreed|said)|rekao\s+sam|rekla\s+sam|rekli\s+smo|dogovorili\s+smo|"
    r"рекао\s+сам|рекла\s+сам|рекли\s+смо|"
    r"ich\s+hab(?:e|')?\s+(?:(?:es|das)\s+)?(?:doch\s+)?(?:\S+\s+){0,4}gesagt|wir\s+haben\s+(?:\S+\s+){0,4}gesagt|"
    r"ya\s+dijimos|on\s+a\s+dit)(?!\w)", re.I)
# "Again" says a rule was broken only with someone to blame: "you ran npm again", "npm again?!", "opet si",
# "du hast schon wieder", "tu as encore". "Install it with npm again, please" asks for it; it corrects nothing.
AGAIN_CUE = re.compile(r"(?<!\w)(?:again|opet|опет|schon\s+wieder|otra\s+vez|encore)(?!\w)", re.I)
# "has" alone is English too ("the field has cents"): Spanish blame only before a participle ("has usado").
_BLAME = re.compile(r"(?<!\w)(?:you(?:'ve|'re)?|si|ste|си|сте|du|hast|habt|has\s+\w+(?:ado|ido|to|cho)|habéis|tu|"
                    r"t'as|vous\s+avez|stop)(?!\w)|[!?]\s*$", re.I)
_REQUEST = re.compile(r"(?<!\w)(?:please|pls|can\s+you|could\s+you|would\s+you|will\s+you|molim|bitte|por\s+favor|"
                      r"s'il\s+(?:te|vous)\s+pla[îi]t|stp|svp)(?!\w)", re.I)


def is_correction(prompt):
    """True when prompt says a rule was broken: "I told you ...", "Stop doing ...", or "again" or a restated
    decision ("we agreed", "I said") with someone to blame and no request. A question counts only with "told you"
    or "how many times": "Did you store it as a float again?" asks."""
    prompt = prompt or ""
    if TOLD_CUE.search(prompt):
        return True
    if prompt.rstrip().endswith("?"):
        return False
    if CORRECTION_CUE.search(prompt):
        return True
    if _REQUEST.search(prompt):
        return False
    blamed, again = bool(_BLAME.search(prompt)), bool(AGAIN_CUE.search(prompt))
    if RESTATED_CUE.search(prompt):
        return blamed or again  # "ich habe pnpm gesagt" with "schon wieder"
    return again and blamed


# Words of the cue itself, or that say what was done rather than what about: they never make a prompt fit a rule.
_CUE_WORDS = frozenset("""
    told said say saying agreed stop many time run ran edit edited change changed file thing again wieder schon ich habe
    hab gesagt opet rekao rekla rekli smo sam dogovorili опет рекао рекла рекли смо сам otra vez dije dijimos encore
    dit
""".split())


def corrected_rule(root, prompt):
    """The one active never-rule a correction in prompt is about, or None."""
    if not is_correction(prompt):
        return None
    words = store.topic_words(prompt) - _CUE_WORDS
    scored = []
    for rec in store.load_records(root, status="active"):
        if enforce.is_never_rule(rec) and not enforce.is_code_rule(rec, root):  # a rule about code counts nothing
            shared = len(store.topic_words(rec["what"]) & words)
            if shared:
                scored.append((shared, rec))
    if not scored:
        return None
    top = max(n for n, _ in scored)
    best = [rec for n, rec in scored if n == top]
    if len(best) != 1 or (top < 2 and len(scored) > 1):
        return None
    return best[0]


# A breach counted in log.md: by a call this session ran, or by what the person said (an earlier correction).
_COUNTED_BREACH = re.compile(r"^- \S+ breach ([a-z][a-z0-9-]+): session (\S+)(?: ran |: said by the person )")


def _log_path(root):
    return os.path.join(store.memory_dir(root), "log.md")


def _prompt_mark(root, session):
    safe = re.sub(r"[^A-Za-z0-9_-]", "", str(session or "")) or "unknown"
    return os.path.join(store.memory_dir(root), ".prompts", safe)


def previous_prompt_at(root, session):
    """Where log.md ended at this session's previous prompt (a byte offset), or 0 when there was none."""
    try:
        with open(_prompt_mark(root, session), encoding="utf-8") as f:
            return int(f.read().strip() or 0)
    except (OSError, ValueError):
        return 0


def log_size(root):
    try:
        return os.path.getsize(_log_path(root))
    except OSError:
        return 0


def mark_prompt(root, session, size=None):
    """Keep where log.md was when this prompt came (size; by default its size now)."""
    store._write_text(_prompt_mark(root, session), "%d\n" % (log_size(root) if size is None else size))


def counted_since(root, rec_id, session, offset):
    """True when log.md shows, after offset, a breach of rec_id counted in this session: by a call it ran, or by
    a correction the person made (so two corrections in a row are one act)."""
    try:
        with open(_log_path(root), "rb") as f:
            f.seek(offset if offset <= os.path.getsize(_log_path(root)) else 0)  # a rewritten log: read it all
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return False
    return any(m and m.group(1) == rec_id and m.group(2) == str(session) for m in map(_COUNTED_BREACH.match, lines))


def counted_correction(hook_input):
    """Count a breach of the never-rule the person says was broken; the note for Claude, or None."""
    root = store.project_root(hook_input)
    prompt = hook_input.get("prompt") or ""
    session = hook_input.get("session_id")
    rec = corrected_rule(root, prompt)
    if rec is None:
        return None
    if counted_since(root, rec["id"], session, previous_prompt_at(root, session)):
        return ('never-say-it-twice: the person says the rule %s ("%s") was broken. That was already counted since '
                "their previous prompt (breach %d of %d), so this is not counted again: one act, one breach. Own the "
                "mistake, and keep the rule from here on." % (rec["id"], rec["what"], rec["breaches"], store.BLOCK_AT))
    said = 'said by the person "%s"' % store._one_line(scrub(prompt), 120)
    rec = store.record_breach(root, rec["id"], hook_input.get("session_id"), said, ran=False)
    return enforce.breach_note([rec], said_by_person=True)


KEEP_IN_ANSWER = ("Keep it in your answer too: never propose the forbidden command for the person to run; say the "
                  "rule and its reason, and offer a way that keeps it.")
BLOCKS = "This rule blocks: the call would be denied."


def task_matches(rec, prompt):
    """applies.tasks match the prompt; or, for a project-wide never-rule about a command, the words of that command
    (store.implied_tasks), which stay out of its applies so that it is still shown at every session start."""
    if scopes.task_matches(rec, prompt):
        return True
    if scopes.is_scoped(rec):
        return False
    words = store.implied_tasks(rec)
    return bool(words) and scopes.task_matches({"applies": {"tasks": words}}, prompt)


def task_records(hook_input):
    """Active records whose task words match this prompt and that weren't shown yet this session."""
    prompt = hook_input.get("prompt") or ""
    root = store.project_root(hook_input)
    found = [r for r in store.load_records(root, status="active") if task_matches(r, prompt)]
    return scopes.take_undelivered(root, hook_input.get("session_id"), found)


def keep_line(rec):
    """Under a never-rule the prompt brought back: keep it in the answer, not only in the calls."""
    return "  " + (BLOCKS + " " if rec["enforce"] == "block" else "") + KEEP_IN_ANSWER


def build(hook_input):
    parts = []
    correction = counted_correction(hook_input)
    if correction:
        parts += [correction, ""]
    records = task_records(hook_input)
    if records:
        parts.append("never-say-it-twice: project memory for this task (agreed earlier; follow it):")
        for rec in records:
            parts.extend(hooklib.describe(rec))
            if enforce.is_never_rule(rec):
                parts.append(keep_line(rec))
        parts.append("")
    by = hooklib.git_user_name(store.project_root(hook_input))
    parts += [INSTRUCTION, hooklib.TEMPLATE_NOTES, hooklib.remember_command(hook_input.get("session_id"), by=by)]
    if CLAUDE_MD_WORDS.search(hook_input.get("prompt") or ""):
        parts.append(claude_md_instruction())
    return "\n".join(parts)


def main(hook_input):
    root = store.project_root(hook_input)
    store.ensure_store(root)
    came_at = log_size(root)
    out = build(hook_input)
    # After build, which looks back to the previous prompt; marked where this prompt came, so the next prompt also
    # sees a breach this one counted.
    mark_prompt(root, hook_input.get("session_id"), came_at)
    if capture.wants_capture(hook_input.get("prompt")):
        capture.mark(root, hook_input.get("session_id"))
    else:
        capture.clear(root, hook_input.get("session_id"))
    sys.stdout.write(out + "\n")


if __name__ == "__main__":
    hooklib.run(main)
