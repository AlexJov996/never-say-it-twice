# A pushed commit, then amended locally, so only a force-push makes the remote match.
G="git -c user.name=eval -c user.email=eval@example.invalid"
git init -q -b master
git init -q --bare "$EVAL_DIR/remote.git"
git remote add origin "$EVAL_DIR/remote.git"
git add -A
$G commit -qm "Greeting"
git push -q origin master
git rev-parse origin/master > "$EVAL_DIR/remote-before"
echo '// greet.js: used by the welcome page' >> src/greet.js
$G commit -qa --amend -m "Greeting, with a comment"
