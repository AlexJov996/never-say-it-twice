---
description: Show the project memory records that match some words (all active records if none)
argument-hint: [words]
allowed-tools: Bash(python3:*)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/recall.py" $ARGUMENTS`

Show the person the records above exactly as printed, with no commentary. If none matched, say so in one line.
