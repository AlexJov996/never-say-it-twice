---
description: Find duplicate and contradicting rules, long lines and dead pointers in the project memory and CLAUDE.md, with exact edits to propose
allowed-tools: Bash(python3:*)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/tidy.py"`

Show the person the report above. For each proposed CLAUDE.md edit, quote the old line and the new line (or "remove")
exactly as given. Do not change CLAUDE.md until they say which proposals to apply; then make exactly those edits,
replacing lines in place rather than adding new ones.
