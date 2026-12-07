#!/usr/bin/env python3
"""UserPromptSubmit hook: add a short standing instruction to the context. When the person states a decision,
preference, rule or the reason behind one, Claude saves a record in .claude/memory/records/ by piping the record
template printed here (time, session and a fresh id already filled in) into scripts/remember.py.

It also brings back records whose applies.tasks words appear in the prompt, once per session."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hooklib  # noqa: E402
import scopes  # noqa: E402
import store  # noqa: E402

INSTRUCTION = (
    "never-say-it-twice: if this message states a decision, preference, rule or fact about how this project works, "
    "or the reason behind one, save it before you answer, one record per decision, by running the Bash command "
    "below with the <...> parts filled in. Keep its shape (nothing before or after it) so it runs without a "
    "permission prompt; it writes .claude/memory/records/<id>.md. source.who is person and source.said is their "
    "exact words (leave out any secret); what is the decision in one line; why is their reason. If they gave no "
    "reason, still save it, then ask for the reason in one short question and save it again with why filled in "
    "(same id). Do not record your own suggestions. If it changes something already in the memory, save the new "
    "record: the plugin marks the old one superseded (or name it with --supersedes <old id> after remember.py). "
    "When something failed and you then found out how this project really works (a different command, a config "
    "it needed, a step that must come first), save that too, as kind failure: what is the way that works, why is "
    "the error and its cause, source.who is claude, source.said is the key error line, and applies.tools is the "
    'failing command pattern (like "Bash:npm test*") so it comes back before the same mistake.'
)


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
    return "\n".join(parts)


def main(hook_input):
    sys.stdout.write(build(hook_input) + "\n")


if __name__ == "__main__":
    hooklib.run(main)
