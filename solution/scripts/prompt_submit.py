#!/usr/bin/env python3
"""UserPromptSubmit hook: add a short standing instruction to the context. When the person states a decision,
preference, rule or the reason behind one, Claude saves a record in .claude/memory/records/ by piping the record
template printed here (time, session and a fresh id already filled in) into scripts/remember.py."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hooklib  # noqa: E402

INSTRUCTION = (
    "never-say-it-twice: if this message states a decision, preference, rule or fact about how this project works, "
    "or the reason behind one, save it before you answer, one record per decision, by running the Bash command "
    "below with the <...> parts filled in. Keep its shape (nothing before or after it) so it runs without a "
    "permission prompt; it writes .claude/memory/records/<id>.md. source.who is person and source.said is their "
    "exact words (leave out any secret); what is the decision in one line; why is their reason. If they gave no "
    "reason, still save it, then ask for the reason in one short question and save it again with why filled in "
    "(same id). Do not record your own suggestions. If it changes something already in the memory, save the new "
    "record: the plugin marks the old one superseded (or name it with --supersedes <old id> after remember.py)."
)


def build(hook_input):
    return "\n".join((INSTRUCTION, hooklib.TEMPLATE_NOTES, hooklib.remember_command(hook_input.get("session_id"))))


def main(hook_input):
    sys.stdout.write(build(hook_input) + "\n")


if __name__ == "__main__":
    hooklib.run(main)
