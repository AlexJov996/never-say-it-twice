**Their words:**

[pasted: output of the /context command, a table of token use, about 80 lines]

In solution/scripts/failures.py, _PRINTED_EXIT takes a bare "status N" line as an exit code, so "HTTP status 200" from curl -w, "deploy status 3" and "Status: 2" count as failures and make false failure records. Tests first in solution/tests/test_failures.py: printed_exit_code is False for ("HTTP status 200", "curl -s -o /dev/null -w 'HTTP status %{http_code}' http://x"), ("Status 404", "curl -s x"), ("deploy status 3", "kubectl rollout status x"), ("Status: 2", "x"); still True for ("exit status 1", "x"), ("EXIT: 1", "./build.sh; echo EXIT: $?"), ("exit code: 127", "x"), ("rc=1", "x"), ("done\n2", "make; echo $?"). Fix: "status" counts only as "exit status" (or "exit-status"); keep exit, exit code, rc, return code, retcode. Run the tests, ./check, commit as "A printed status line is an exit code only after exit".

**What I did:**

- I added PrintedExitCodeTest to test_failures.py with your cases. I also added "exit-status 1", "return code 2" and "retcode=3", and the existing "status 1" from `echo status $?`. Before the fix it failed on the four status lines, on "exit-status 1", and on "retcode=3": retcode was on the keep list but was never in the regex.
- In failures._PRINTED_EXIT, "status" now counts only after "exit" (a space or "-" between). "retcode" now counts, like "return code".
- An existing test in test_hooks.py prints "status 1" from `./run.sh; echo status $?`. That's a real exit code, because the command asked for $?. So the $? fallback (_PRINTED_CODES) now also takes a label followed by a space. The label must start with a letter, so PIPESTATUS output "1 0" is still read as two codes; my first attempt broke that, the test caught it, and I fixed it.
- Results: 289 tests OK, ./check "All good".
- I committed the change and this entry together, as they asked last time.

**Files changed:** solution/scripts/failures.py, solution/tests/test_failures.py, .worklog/2026-12-08T142003Z-status-line-not-exit-code.md

**Where it stands:** done.
