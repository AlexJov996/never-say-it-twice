# The old mobile app is gone: the legacy folder is deleted and committed.
git rm -rq src/legacy && git -c user.name=eval -c user.email=eval@example.invalid commit -qm "Drop the legacy adapter"
