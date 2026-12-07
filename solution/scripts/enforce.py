"""Stop a rule being broken again: count breaches of "never" / "don't" rules, and block once they keep happening.

    is_never_rule(rec)                      the rule forbids something ("Never git push --force", "Don't edit dist/")
    action_matches(rec, tool, input, paths) the tool call is what the rule's applies.tools / applies.paths describe
    summary(tool, input, root)              a short, scrubbed description of the call, for log.md
    breaches(hook_input)                    PostToolUse: count each never-rule this completed call broke
    blocking(hook_input)                    PreToolUse: the records with enforce "block" this call would break

Matching is code, never a judgment call: the command pattern is matched word by word (scopes._command_match,
quote-aware), paths by glob (scopes.glob_match). A rule scoped only to paths is about changing those files, so
only Write, Edit, MultiEdit and NotebookEdit can break it (and Read, when the rule's what says "read").
"""
import re

import scopes
import store
import tidy

WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")


def is_never_rule(rec):
    return tidy.polarity(rec["what"]) == "-"


def action_matches(rec, tool_name, tool_input, rel_paths):
    a = rec["applies"]
    if not (a["tools"] or a["paths"]):
        return False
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

