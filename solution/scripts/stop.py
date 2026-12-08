#!/usr/bin/env python3
"""Stop hook: the safety net for "remember what was agreed".

Reads the session transcript, looks at what the person wrote since the last record was written, and writes a
record (with their exact words) for each decision-shaped statement that has none yet. Claude normally writes these
records itself while answering (see prompt_submit.py); this catches the ones it missed.

Does nothing when stop_hook_active is set, so it can never loop.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import decisions  # noqa: E402
import capture  # noqa: E402
import failures  # noqa: E402
import hooklib  # noqa: E402
import store  # noqa: E402

TAIL_BYTES = 4 * 1024 * 1024  # long sessions: only the end of the transcript matters
MAX_MESSAGES = 20
_NOISE = ("<command-", "<local-command", "<system-reminder", "<bash-", "<task-notification", "Caveat:",
          "[Request interrupted")
_WRITE_TOOLS = {"Write", "Edit", "MultiEdit"}


def read_transcript(path):
    if not path or not os.path.isfile(path):
        return []
    with open(path, "rb") as f:
        size = os.path.getsize(path)
        if size > TAIL_BYTES:
            f.seek(size - TAIL_BYTES)
            f.readline()  # drop the partial line
        raw = f.read().decode("utf-8", "replace")
    entries = []
    for line in raw.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries


def person_text(entry):
    """The text the person typed, or None if this entry is not a message from them."""
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isCompactSummary"):
        return None
    message = entry.get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        text = "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    else:
        return None
    text = text.strip()
    if not text or text.startswith(_NOISE):
        return None
    return text


def writes_a_record(entry):
    if entry.get("type") != "assistant":
        return False
    content = (entry.get("message") or {}).get("content")
    if not isinstance(content, list):
        return False
    for block in content:
        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") in _WRITE_TOOLS:
            path = str((block.get("input") or {}).get("file_path", "")).replace("\\", "/")
            if "/.claude/memory/records/" in "/" + path.lstrip("/"):
                return True
    return False


def messages_to_check(entries):
    """(timestamp, text) of the person's messages since the last record was written, starting with the message
    that led to that write (it may hold a second decision Claude didn't record)."""
    people = [(i, e) for i, e in enumerate(entries) if person_text(e) is not None]
    last_write = max((i for i, e in enumerate(entries) if writes_a_record(e)), default=-1)
    start = 0
    if last_write >= 0:
        before = [n for n, (i, _) in enumerate(people) if i < last_write]
        start = before[-1] if before else 0
    return [(e.get("timestamp", ""), person_text(e)) for _, e in people[start:]][-MAX_MESSAGES:]


def _norm(text):
    return " ".join(re.findall(r"[^\W_]+(?:'[^\W_]+)*", store.nfc(text).lower()))


def already_recorded(found, records, session_id):
    said = _norm(found["said"])
    words = store.topic_words(found["said"])
    for rec in records:
        their = _norm(rec["source"]["said"])
        if their and said and (said in their or their in said):
            return True
        theirs = store.topic_words(rec["source"]["said"] + " " + rec["what"])
        if words and theirs and len(words & theirs) / len(words) >= 0.7:
            return True
    probe = {"id": "", "kind": found["kind"], "what": found["what"],
             "applies": {"paths": [], "tasks": [], "tools": []}}
    same = store.find_same_subject(None, probe, [r for r in records if r["status"] == "active"])
    return same is not None and same["source"]["session"] == (session_id or "")


def utc_seconds(timestamp):
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", timestamp or "")
    return m.group(1) + "Z" if m else store.now_utc()


def settle_failures(hook_input):
    """Keep this turn's not-found failures that no working form followed (failures.settle). One line, or None."""
    try:
        kept = failures.settle(store.project_root(hook_input), hook_input.get("session_id") or "")
    except Exception as err:  # learning is a nicety: never let it cost the rest of the hook
        sys.stderr.write("never-say-it-twice: failures skipped (%s)\n" % err.__class__.__name__)
        return None
    if not kept:
        return None
    return "never-say-it-twice learned from a failure: " + "; ".join(
        "%s (%s)" % (store._one_line(r["what"], 120), r["id"]) for r in kept)


def main(hook_input):
    if hook_input.get("stop_hook_active"):
        return
    learned = settle_failures(hook_input)
    capture.clear(store.project_root(hook_input), hook_input.get("session_id"))
    lines = [learned] if learned else []
    lines += remember_decisions(hook_input)
    if lines:
        hooklib.emit({"systemMessage": "\n".join(lines)})


def remember_decisions(hook_input):
    """Save the decisions the person stated that are not in the memory yet. The lines to show, or []."""
    entries = read_transcript(hook_input.get("transcript_path"))
    if not entries:
        return []
    root = store.project_root(hook_input)
    session_id = hook_input.get("session_id") or ""
    records = store.load_records(root)
    added = []
    git_name = None
    for timestamp, text in messages_to_check(entries):
        for found in decisions.find_decisions(text):
            if already_recorded(found, records, session_id):
                continue
            if not found.get("by") and git_name is None:
                git_name = hooklib.git_user_name(root)
            rec = store.new_record(found["kind"], found["what"], why=found["why"], who="person",
                                   said=found["said"], session=session_id, when=utc_seconds(timestamp),
                                   until=found.get("until") or "never", by=", ".join(found.get("by") or []) or git_name)
            rec, _ = store.add_record(root, rec)
            records = store.load_records(root)
            added.append(rec)
    if not added:
        return []
    lines = ["never-say-it-twice remembered: " + "; ".join(
        "%s (%s)" % (store._one_line(r["what"], 60), r["id"]) for r in added)]
    return lines + [line for r in added for line in (store.replaced_line(r), store.kept_line(r)) if line]


if __name__ == "__main__":
    hooklib.run(main)
