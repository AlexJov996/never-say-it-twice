**Their words:**

In solution/scripts/enforce.py, _implied_match turns "--force" in an implied pattern into "--force*"; "-f" is the same flag and is missed. Tests first in solution/tests/test_enforce.py: a record "Never force-push to main" saved with applies empty must match "git push -f origin main", "git push origin main -f", "git push -fu origin main", "git push --force origin main", "git push --force-with-lease origin main", and not "git push origin main" nor "git push -f origin develop"; a record "Never git push --force in this repo" must match "git push -f" and "git -c x=y push -f". Fix: for each implied pattern holding "--force*", also try the same pattern with "-f*" in its place (a glob, so "-fu" and "-f" both match), and make scopes._command_match treat a pattern word "-f*" as an option that may sit anywhere after the program, like it already does for other "-" words. Mention it in README.md where force-push is described ("counts -f too"). Run the tests, ./check, commit as "A force-push with -f counts too".

**What I did:**

- I added test_dash_f_is_force_too to test_enforce.py with the cases you listed. It failed on exactly the five -f commands.
- In enforce._implied_match, each pattern that holds "--force*" is now also tried with "-f*" in its place. After that, the test passed.
- scopes._command_match needed no code change: it already takes every pattern word that starts with "-" as an option anywhere after the subcommand. I only added "-f*" to its docstring.
- I added a sentence to the force-push part of README.md: "It counts -f too".
- Results: 283 tests OK. ./check gave no FAIL and one WARN: the previous work-log entry is not committed.
- I committed 62a874c "A force-push with -f counts too". Neither work-log entry is committed.

**Files changed:** solution/scripts/enforce.py, solution/scripts/scopes.py, solution/tests/test_enforce.py, README.md, .worklog/2026-12-08T140923Z-force-push-dash-f.md

**Where it stands:** done. The two work-log entries from today are waiting to be committed.
