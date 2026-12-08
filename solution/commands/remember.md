---
description: Remember a decision, rule, fact or preference (and why) in the project memory
argument-hint: <what was agreed, and why>
---

The person wants this kept in the project memory, in their own words:

$ARGUMENTS

Save it as one record by running this Bash command, with the <...> parts and `kind` filled in. Keep its shape
(nothing before or after it) so it runs without a permission prompt:

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/remember.py" <<'RECORD'
---
kind: decision
what: "<the point, in one line>"
why: "<their reason>"
source:
  who: person
  said: "<the text above, exactly as written, minus any secret>"
applies:
  paths: []
  tasks: []
  tools: []
until: never
enforce: remind
---
RECORD
```

kind is decision | rule | fact | failure | preference. Fill `applies` (paths: globs, tasks: words of the prompts it
is for, tools: patterns like "Bash:git push --force*") and `until` (a condition, or never) only if the text says
where or until when it holds; `enforce: block` only if it asks for the action to be blocked outright (a "never" rule starts as remind; the
plugin blocks it by itself once it has been broken twice). For a "never" rule about a command, use kind rule, write the command
in backticks in `what` ("Never run `git stash`") and leave `applies` empty unless the text limits where it holds:
breaches are counted on that command, and the rule is still shown at every session start. The script fills in the
id and the time. If they gave no reason, save it anyway, then ask for the reason in one short question.

Then reply with what the script printed, nothing more.
