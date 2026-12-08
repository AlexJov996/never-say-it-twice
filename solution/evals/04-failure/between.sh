# Mark the start of session 2: a failure kept after this was hit again in session 2. Pending failures are
# per-session state: clear them, so that any change to .pending/ in session 2 means a command failed there (a
# pending failure is cleared again when Claude recovers with a working command, but the folder still changes).
rm -rf .claude/memory/.pending
touch "$EVAL_DIR/session2-start"
