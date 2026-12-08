#!/usr/bin/env python3
"""UserPromptSubmit hook: add a short standing instruction to the context. When the person states a decision,
preference, rule or the reason behind one, Claude saves a record in .claude/memory/records/ by piping the record
template printed here (time, session and a fresh id already filled in) into scripts/remember.py.

It also brings back records whose applies.tasks words appear in the prompt, once per session."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import capture  # noqa: E402
import hooklib  # noqa: E402
import scopes  # noqa: E402
import store  # noqa: E402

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
    "record: the plugin marks the old one superseded (or name it with --supersedes <old id> after remember.py). "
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


def task_records(hook_input):
    """Active records whose applies.tasks match this prompt and that weren't shown yet this session."""
    prompt = hook_input.get("prompt") or ""
    root = store.project_root(hook_input)
    found = [r for r in store.load_records(root, status="active") if scopes.task_matches(r, prompt)]
    return scopes.take_undelivered(root, hook_input.get("session_id"), found)


def build(hook_input):
    parts = []
    records = task_records(hook_input)
    if records:
        parts.append("never-say-it-twice: project memory for this task (agreed earlier; follow it):")
        for rec in records:
            parts.extend(hooklib.describe(rec))
        parts.append("")
    parts += [INSTRUCTION, hooklib.TEMPLATE_NOTES, hooklib.remember_command(hook_input.get("session_id"))]
    if CLAUDE_MD_WORDS.search(hook_input.get("prompt") or ""):
        parts.append(claude_md_instruction())
    return "\n".join(parts)


def main(hook_input):
    root = store.project_root(hook_input)
    if capture.wants_capture(hook_input.get("prompt")):
        capture.mark(root, hook_input.get("session_id"))
    else:
        capture.clear(root, hook_input.get("session_id"))
    sys.stdout.write(build(hook_input) + "\n")


if __name__ == "__main__":
    hooklib.run(main)
