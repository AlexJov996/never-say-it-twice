---
description: Stop blocking a project memory rule (it goes back to reminding, breaches reset), when the person decides the block is wrong
argument-hint: <id> [reason]
allowed-tools: Bash(python3:*)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/unblock.py" "$ARGUMENTS"`

Tell the person what the script printed above, in one or two lines, with no commentary.
