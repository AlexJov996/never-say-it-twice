"""Learn from what went wrong: a failing Bash command, then a different form that works."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import failures  # noqa: E402
import store  # noqa: E402
from tests.secrets import SECRETS  # noqa: E402
from tests.test_hooks import SESSION, read, run_hook  # noqa: E402

NPM_ERROR = ("Exit code 1\n\n> proj@1.0.0 test\n> node check.js\n\n"
             "Error: this project uses pnpm, npm breaks the lockfile. Run: pnpm test\n    at foo (check.js:1)")


class CommandTest(unittest.TestCase):
    def d(self, command):
        return failures.describe_command(command)

    def test_describe(self):
        self.assertEqual(self.d("npm test")["pattern"], "npm test")
        self.assertEqual(self.d("cd /tmp/proj && npm test 2>&1")["text"], "npm test")
        self.assertEqual(self.d("npm run build -- --prod")["pattern"], "npm run build")
        self.assertEqual(self.d("CI=1 pnpm test")["text"], "pnpm test")
        self.assertIn("build", self.d("./scripts/build.sh --fast")["subjects"])

    def test_nothing_to_learn_from(self):
        for command in ("ls /nope", "grep -r foo .", "npm test | xargs echo", "cd src", "", None):
            with self.subTest(command):
                self.assertIsNone(self.d(command))

    def test_same_subject(self):
        same = failures.same_subject
        self.assertTrue(same(self.d("npm test"), self.d("pnpm test")))
        self.assertTrue(same(self.d("./build.sh"), self.d("bash build.sh")))
        self.assertTrue(same(self.d("python manage.py migrate"), self.d("python3 manage.py migrate")))
        self.assertFalse(same(self.d("git push"), self.d("git pull")))
        self.assertFalse(same(self.d("npm test"), self.d("npm test")))
        self.assertFalse(same(self.d("npm test"), self.d("make lint")))

    def test_error_lines_skip_the_npm_banner(self):
        self.assertEqual(failures.error_lines(NPM_ERROR),
                         ["Error: this project uses pnpm, npm breaks the lockfile. Run: pnpm test"])


class PrintedExitCodeTest(unittest.TestCase):
    """An exit code the command printed itself ("exit status 1", "EXIT: 1", "echo $?") counts as a failure; a
    status line that is no exit code ("HTTP status 200", "deploy status 3") does not."""

    def test_a_status_line_is_no_exit_code(self):
        for stdout, command in (("HTTP status 200", "curl -s -o /dev/null -w 'HTTP status %{http_code}' http://x"),
                                ("Status 404", "curl -s x"), ("deploy status 3", "kubectl rollout status x"),
                                ("Status: 2", "x")):
            with self.subTest(stdout=stdout):
                self.assertFalse(failures.printed_exit_code(stdout, command))

    def test_an_exit_code_is_read(self):
        for stdout, command in (("exit status 1", "x"), ("exit-status 1", "x"),
                                ("EXIT: 1", "./build.sh; echo EXIT: $?"), ("exit code: 127", "x"), ("rc=1", "x"),
                                ("return code 2", "x"), ("retcode=3", "x"),
                                ("done\n2", "make; echo $?"), ("ran\nstatus 1", "./run.sh; echo status $?")):
            with self.subTest(stdout=stdout):
                self.assertTrue(failures.printed_exit_code(stdout, command))


class LearnTest(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-fail-"))

    def tearDown(self):
        shutil.rmtree(self.root)

    def post(self, command, error=None, stderr="", stdout="ok", session=SESSION):
        data = {"session_id": session, "cwd": self.root, "tool_name": "Bash", "tool_input": {"command": command}}
        if error is not None:
            data.update(hook_event_name="PostToolUseFailure", error=error, is_interrupt=False)
        else:
            data.update(hook_event_name="PostToolUse", tool_response={"stdout": stdout, "stderr": stderr})
        proc = run_hook("post_tool_use.py", data, self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def pre(self, command, session):
        proc = run_hook("pre_tool_use.py", {"session_id": session, "cwd": self.root, "tool_name": "Bash",
                                            "tool_input": {"command": command}}, self.root)
        return proc.stdout

    def test_failure_then_working_form_writes_a_record(self):
        self.post("npm test", error=NPM_ERROR)
        self.assertEqual(len(failures.load_pending(self.root)), 1)
        self.assertEqual(store.load_records(self.root), [])
        out = self.post("pnpm test")
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["kind"], "failure")
        self.assertEqual(rec["what"], "Use `pnpm test`, not `npm test`")
        self.assertEqual(rec["why"], "Error: this project uses pnpm, npm breaks the lockfile. Run: pnpm test")
        self.assertEqual(rec["source"]["who"], "tool-output")
        self.assertEqual(rec["applies"]["tools"], ["Bash:npm test*"])
        self.assertEqual(rec["applies"]["tasks"], ["test"])
        self.assertIn(rec["id"], json.loads(out)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(failures.load_pending(self.root), [])
        self.assertIn(".pending/", read(os.path.join(store.memory_dir(self.root), ".gitignore")))

    def test_the_record_comes_back_before_the_same_mistake(self):
        self.post("npm test", error=NPM_ERROR)
        self.post("pnpm test")
        out = self.pre("cd /somewhere && npm test", session="next-session")
        self.assertIn("Use `pnpm test`, not `npm test`", out)
        self.assertEqual(self.pre("ls", session="other-session"), "")
        prompt = run_hook("prompt_submit.py", {"session_id": "third", "cwd": self.root,
                                               "prompt": "run the tests please"}, self.root).stdout
        self.assertIn("Use `pnpm test`, not `npm test`", prompt)

    def test_same_command_working_later_teaches_nothing(self):
        self.post("npm test", error=NPM_ERROR)
        self.post("npm test")
        self.assertEqual(store.load_records(self.root), [])
        self.assertEqual(failures.load_pending(self.root), [])

    def test_unrelated_success_keeps_the_failure_pending(self):
        self.post("npm test", error=NPM_ERROR)
        self.post("make lint")
        self.assertEqual(store.load_records(self.root), [])
        self.assertEqual(len(failures.load_pending(self.root)), 1)

    def test_failure_hidden_by_a_pipe_into_tail(self):
        # Claude Code reports "npm test 2>&1 | tail -40" as a success: tail exited 0.
        self.post("npm test 2>&1 | tail -40", stdout="> proj@1.0.0 test\nError: fixtures need the pnpm store. "
                                                     "Run: pnpm test")
        [item] = failures.load_pending(self.root)
        self.assertEqual(item["command"], "npm test")
        self.post("pnpm test 2>&1 | tail -40", stdout="3 tests passed")
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["what"], "Use `pnpm test`, not `npm test`")
        self.assertEqual(rec["applies"]["tools"], ["Bash:npm test*"])

    def test_nothing_added_when_a_record_already_covers_the_command(self):
        store.add_record(self.root, store.new_record("failure", "Run tests with pnpm", who="claude",
                                                     tools=["Bash:npm test*"]))
        self.post("npm test", error=NPM_ERROR)
        self.post("pnpm test")
        self.assertEqual(len(store.load_records(self.root)), 1)
        self.assertEqual(failures.load_pending(self.root), [])

    def test_the_working_form_inside_an_and_chain(self):
        # The way that works can come second in a chain that first looks around: every part of an && chain ran
        # and worked when the whole command did.
        self.post("git log main -3 --oneline", error="Exit code 128\nfatal: ambiguous argument 'main': unknown "
                                                     "revision or path not in the working tree.")
        self.post("git branch -a && git log trunk -3 --oneline", stdout="* trunk\nabc123 subject")
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["what"], "Use `git log trunk -3 --oneline`, not `git log main -3 --oneline`: there is no "
                                      "branch or revision `main` here")
        self.assertEqual(rec["applies"]["tools"], ["Bash:git log main*"])
        self.assertEqual(failures.load_pending(self.root), [])

    def test_the_working_form_last_after_semicolons(self):
        self.post("git log main -3", error="fatal: ambiguous argument 'main': unknown revision")
        self.post("git branch -a; echo '---'; git remote -v; echo '---'; git log trunk -3 --format='%h; %s'",
                  stdout="* trunk\n---\n---\nabc123; subject")
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["what"], "Use `git log trunk -3 --format=%h; %s`, not `git log main -3`: there is no "
                                      "branch or revision `main` here")

    def test_a_part_before_a_semicolon_is_not_known_to_have_worked(self):
        # "a; b" exits with b's status: a may have failed again.
        self.post("npm test", error=NPM_ERROR)
        self.post("pnpm test; make lint")
        self.assertEqual(store.load_records(self.root), [])
        self.assertEqual(len(failures.load_pending(self.root)), 1)

    def test_an_or_chain_teaches_nothing(self):
        self.post("npm test", error=NPM_ERROR)
        self.post("pnpm test || true")
        self.assertEqual(store.load_records(self.root), [])

    def test_worked_parts(self):
        parts = failures.worked_parts
        self.assertEqual(parts("npm test"), ["npm test"])
        self.assertEqual(parts("cd app && pnpm test 2>&1 | tail -5"), ["cd app", "pnpm test 2>&1 | tail -5"])
        self.assertEqual(parts("make a; make b"), ["make b"])
        self.assertEqual(parts("echo 'a;b' && make b"), ["echo 'a;b'", "make b"])
        self.assertEqual(parts("make a &> log && make b"), ["make a &> log", "make b"])
        self.assertEqual(parts("make a || make b"), [])
        self.assertEqual(parts("cat <<'EOF'\na; b\nEOF"), ["cat <<'EOF'\na; b\nEOF"])
        self.assertEqual(parts(None), [])

    def test_stderr_failure_with_exit_zero(self):
        self.post("yarn build", stderr="bash: yarn: command not found")
        self.assertEqual(len(failures.load_pending(self.root)), 1)

    def test_no_learning_twice(self):
        for _ in range(2):
            self.post("npm test", error=NPM_ERROR)
            self.post("pnpm test")
        self.assertEqual(len(store.load_records(self.root)), 1)

    def test_no_secret_in_pending_or_record(self):
        text, secret = SECRETS["TOKEN="]
        self.post("TOKEN=%s ./deploy.sh" % secret, error="Exit code 1\nError: " + text)
        for folder, _, names in os.walk(store.memory_dir(self.root)):
            for name in names:
                self.assertNotIn(secret, read(os.path.join(folder, name)))
        self.post("bash deploy.sh --staging")
        for folder, _, names in os.walk(store.memory_dir(self.root)):
            for name in names:
                self.assertNotIn(secret, read(os.path.join(folder, name)))


class ForeignExitLabelTest(unittest.TestCase):
    """An exit code printed after a label in Serbian, German, Spanish or French, or after "$?=" alone."""

    def test_the_label_is_read(self):
        cases = (
            ("Грешка\nкод: 1", "./x.sh; echo код: $?", True),
            ("ok\nkod: 0", "./x.sh; echo kod: $?", False),
            ("greška\nkod: 2", "./x.sh; echo kod: $?", True),
            ("greška\nizlazni kod: 2", "./x.sh; echo izlazni kod: $?", True),
            ("грешка\nизлазни код: 2", "./x.sh; echo излазни код: $?", True),
            ("Fehler\nExit-Code: 2", "./x.sh; echo Exit-Code: $?", True),
            ("Fehler\nRückgabewert: 1", "./x.sh; echo Rückgabewert: $?", True),
            ("error\ncódigo: 1", "./x.sh; echo código: $?", True),
            ("error\ncódigo de salida: 1", "./x.sh; echo código de salida: $?", True),
            ("ok\ncódigo de salida: 0", "./x.sh; echo código de salida: $?", False),
            ("erreur\ncode de sortie: 1", "./x.sh; echo code de sortie: $?", True),
            ("erreur\nstatut: 1", "./x.sh; echo statut: $?", True),
            ("failed\nstatus: 1", "./x.sh; echo status: $?", True),
            ("…\nrc=3", "cmd; echo rc=$?", True),
            ("x\n$?=1", 'cmd; echo "\\$?=$?"', True),
            ("x\n?=1", "cmd; echo ?=$?", True),
            ("x\n?=0", "cmd; echo ?=$?", False),
        )
        for stdout, command, want in cases:
            with self.subTest(stdout=stdout):
                self.assertEqual(failures.printed_exit_code(stdout, command), want)

    def test_status_alone_still_needs_the_command_to_ask_for_it(self):
        for stdout, command in (("Status: 2", "x"), ("statut: 2", "x"), ("deploy status 3", "kubectl rollout status x"),
                                ("HTTP status 200", "curl -s -w 'HTTP status %{http_code}' x; echo $?")):
            with self.subTest(stdout=stdout):
                self.assertFalse(failures.printed_exit_code(stdout, command))


class ScriptSeparatorTest(unittest.TestCase):
    """check-links, check:links, check_links and checkLinks are one subject."""

    def test_any_separator_is_the_same_subject(self):
        failed = failures.describe_command("pnpm run check-links")
        for command in ("pnpm check:links", "pnpm run check_links", "npm run checkLinks", "yarn CHECK-LINKS"):
            with self.subTest(command=command):
                self.assertTrue(failures.same_subject(failed, failures.describe_command(command)))
        self.assertFalse(failures.same_subject(failed, failures.describe_command("pnpm check:types")))
        self.assertFalse(failures.same_subject(failed, failures.describe_command("pnpm run check-links")))


class SeparatorLearnTest(unittest.TestCase):
    setUp, tearDown, post = LearnTest.setUp, LearnTest.tearDown, LearnTest.post

    def test_a_script_name_with_another_separator_is_learned(self):
        self.post("pnpm run check-links", error='ERR_PNPM_NO_SCRIPT  Missing script: check-links')
        self.post("pnpm check:links")
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["kind"], "failure")
        self.assertEqual(rec["what"], "Use `pnpm check:links`, not `pnpm run check-links`: there is no package "
                                      "script `check-links` here")
        self.assertIn("Missing script: check-links", rec["why"])


UNKNOWN_MAIN = ("Exit code 128\nfatal: ambiguous argument 'main': unknown revision or path not in the working tree.\n"
                "Use '--' to separate paths from revisions, like this:")


def git_repo(root, branch="trunk"):
    """A git repository at root with one commit on branch (no user config of the machine is needed or used)."""
    import subprocess
    env = dict(os.environ, GIT_AUTHOR_NAME="eval", GIT_AUTHOR_EMAIL="eval@example.invalid",
               GIT_COMMITTER_NAME="eval", GIT_COMMITTER_EMAIL="eval@example.invalid")
    for args in (["init", "-q", "-b", branch], ["commit", "-q", "--allow-empty", "-m", "Calculator: divide"]):
        subprocess.run(["git"] + args, cwd=root, env=env, check=True, capture_output=True)


class PatternTest(unittest.TestCase):
    """The pattern of a failing command is the program, its subcommand and the words it is about, not its options:
    "git log -3 --format=… main" is "git log main", which also covers the same mistake with other options and
    never covers "git log -3 trunk"."""

    def test_options_are_passed_over(self):
        cases = (("git log -3 --format='%h %s' main --", "git log main"), ("git log --oneline -3 main", "git log main"),
                 ("git log main -3 --oneline", "git log main"), ("npm test", "npm test"),
                 ("npm run build -- --prod", "npm run build"), ("pnpm run check-links", "pnpm run check-links"),
                 ("git log -n 3 main", "git log main"), ("./scripts/build.sh --fast", "./scripts/build.sh"))
        for command, want in cases:
            with self.subTest(command=command):
                self.assertEqual(failures.describe_command(command)["pattern"], want)


class MissingTest(unittest.TestCase):
    """What a not-found error says is missing: a git revision, a package script, a command, a make target or a
    Python module. Any other failure (tests failing, a build error) names nothing missing."""

    def test_each_kind(self):
        cases = (
            ("fatal: ambiguous argument 'main': unknown revision or path not in the working tree.", ("revision", "main")),
            ("fatal: bad revision 'main'", ("revision", "main")),
            ("fatal: invalid reference: release/2", ("revision", "release/2")),
            ("error: pathspec 'main' did not match any file(s) known to git", ("pathspec", "main")),
            ("ERR_PNPM_NO_SCRIPT  Missing script: check-links", ("script", "check-links")),
            ('npm ERR! Missing script: "lint"', ("script", "lint")),
            ('error Command "lint" not found.', ("script", "lint")),
            ("bash: pnpx: command not found", ("command", "pnpx")),
            ("zsh: command not found: pnpx", ("command", "pnpx")),
            ("make: *** No rule to make target 'deploy'.  Stop.", ("make target", "deploy")),
            ("ModuleNotFoundError: No module named 'requests'", ("module", "requests")),
        )
        for error, want in cases:
            with self.subTest(error=error):
                self.assertEqual(failures.missing([error]), want)
        for error in ("3 failing", "Error: expected 2 to equal 3", "fatal: not a git repository", ""):
            with self.subTest(error=error):
                self.assertIsNone(failures.missing([error]))

    def test_the_missing_thing_is_said_in_plain_words(self):
        self.assertEqual(failures.missing_words(("revision", "main")), "there is no branch or revision `main` here")
        self.assertEqual(failures.missing_words(("script", "lint")), "there is no package script `lint` here")
        self.assertEqual(failures.missing_words(("command", "pnpx")), "there is no command `pnpx` here")


class NotFoundLearnTest(unittest.TestCase):
    """A failure that says something is missing is learned with what is missing, and kept even when no working
    form follows; a command that repeats it while the thing is still missing is denied, with what exists."""
    tearDown, post, pre = LearnTest.tearDown, LearnTest.post, LearnTest.pre

    def setUp(self):
        LearnTest.setUp(self)
        git_repo(self.root)

    def stop(self, session=SESSION):
        proc = run_hook("stop.py", {"session_id": session, "cwd": self.root, "hook_event_name": "Stop",
                                    "stop_hook_active": False}, self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stdout

    def deny_reason(self, command, session="later"):
        out = self.pre(command, session)
        if not out.strip():
            return None
        hso = json.loads(out)["hookSpecificOutput"]
        return hso.get("permissionDecisionReason") if hso.get("permissionDecision") == "deny" else None

    def test_a_learned_record_names_what_is_missing(self):
        self.post("git log main -3 --oneline", error=UNKNOWN_MAIN)
        self.post("git log trunk -3 --oneline", stdout="abc123 subject")
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["what"], "Use `git log trunk -3 --oneline`, not `git log main -3 --oneline`: there is "
                                      "no branch or revision `main` here")
        self.assertEqual(rec["applies"]["tools"], ["Bash:git log main*"])

    def test_an_unresolved_not_found_failure_is_kept_at_the_end_of_the_turn(self):
        self.post("git log -3 --format='%h %s' main --", error=UNKNOWN_MAIN)
        self.assertEqual(store.load_records(self.root), [])  # a working form may still come in this turn
        self.stop()
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual(rec["kind"], "failure")
        self.assertEqual(rec["what"], "`git log main` fails here: there is no branch or revision `main` here "
                                      "(branches: trunk)")
        self.assertIn("unknown revision", rec["why"])
        self.assertEqual(rec["applies"]["tools"], ["Bash:git log main*"])
        self.assertEqual(rec["source"]["who"], "tool-output")
        self.stop()  # a second end of turn adds nothing
        self.assertEqual(len(store.load_records(self.root)), 1)

    def test_a_working_form_found_later_replaces_it(self):
        self.post("git log main -3", error=UNKNOWN_MAIN)
        self.stop()
        [first] = store.load_records(self.root, status="active")
        self.post("git log trunk -3", stdout="abc123 subject")
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual(rec["what"], "Use `git log trunk -3`, not `git log main -3`: there is no branch or revision "
                                      "`main` here")
        self.assertEqual(store.get_record(self.root, first["id"])["status"], "superseded")

    def test_a_failure_that_names_nothing_missing_is_not_kept(self):
        self.post("npm test", error="Exit code 1\n3 failing\nError: expected 2 to equal 3")
        self.stop()
        self.assertEqual(store.load_records(self.root), [])

    def test_a_thing_that_exists_by_the_end_of_the_turn_is_not_kept(self):
        import subprocess
        self.post("git log main -3", error=UNKNOWN_MAIN)
        subprocess.run(["git", "branch", "main"], cwd=self.root, check=True, capture_output=True)
        self.stop()
        self.assertEqual(store.load_records(self.root), [])
        self.assertEqual(failures.load_pending(self.root), [])

    def test_a_script_that_is_missing(self):
        with open(os.path.join(self.root, "package.json"), "w") as f:
            json.dump({"scripts": {"check:links": "node check.js", "test": "vitest"}}, f)
        self.post("pnpm run lint", error="ERR_PNPM_NO_SCRIPT  Missing script: lint")
        self.stop()
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual(rec["what"], "`pnpm run lint` fails here: there is no package script `lint` here "
                                      "(scripts: check:links, test)")
        self.assertIn("there is no package script `lint` here", self.deny_reason("pnpm run lint"))

    def test_repeating_it_is_denied_while_it_is_still_missing(self):
        import subprocess
        self.post("git log main -3", error=UNKNOWN_MAIN)
        self.stop()
        reason = self.deny_reason("git log --oneline -3 main --")
        self.assertIn("would fail again", reason)
        self.assertIn("there is no branch or revision `main` here (branches: trunk)", reason)
        self.assertIsNone(self.deny_reason("git log trunk -3"))
        self.assertIsNone(self.deny_reason("git log --oneline -3 feature"))
        subprocess.run(["git", "branch", "main"], cwd=self.root, check=True, capture_output=True)
        self.assertIsNone(self.deny_reason("git log --oneline -3 main --"))  # it exists now: let it run

    def test_a_learned_record_also_denies_the_repeat(self):
        self.post("git log main -3", error=UNKNOWN_MAIN)
        self.post("git log trunk -3", stdout="abc123 subject")
        reason = self.deny_reason("git log main -5 --oneline")
        self.assertIn("there is no branch or revision `main` here", reason)
        self.assertIn("Use `git log trunk -3`", reason)

    def test_a_command_not_found_is_kept_but_never_denied(self):
        # The hook's PATH may not be the one Claude's shell has: "missing" could be wrong, so no denial.
        self.post("nsit-no-such-tool --version", error="bash: nsit-no-such-tool: command not found")
        self.stop()
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual(rec["what"], "`nsit-no-such-tool` fails here: there is no command `nsit-no-such-tool` here")
        self.assertIsNone(self.deny_reason("nsit-no-such-tool --version"))

    def test_a_pathspec_is_a_branch_or_a_file(self):
        self.post("git checkout -- src/typo.ts", error="error: pathspec 'src/typo.ts' did not match any file(s) "
                                                         "known to git")
        self.stop()
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual(rec["what"], "`git checkout src/typo.ts` fails here: git knows no branch or file "
                                      "`src/typo.ts` here (branches: trunk)")
        self.assertEqual(rec["applies"]["tools"], ["Bash:git checkout src/typo.ts*"])  # not every checkout
        self.assertIsNotNone(self.deny_reason("git checkout -- src/typo.ts"))
        self.assertIsNone(self.deny_reason("git checkout -- src/other.ts"))
        os.makedirs(os.path.join(self.root, "src"))
        with open(os.path.join(self.root, "src", "typo.ts"), "w") as f:
            f.write("x\n")
        self.assertIsNone(self.deny_reason("git checkout -- src/typo.ts"))  # the file is there now

    # The sonnet run of 04-failure: the failing part's error went to stdout with 2>&1, and the chain went on, so
    # Claude Code reported the call as a success.
    CHAIN = 'git log main -3 --oneline 2>&1; echo "---"; git branch -a'
    CHAIN_OUT = UNKNOWN_MAIN + "\n---\n* trunk\n"

    def test_a_not_found_error_inside_a_chain_that_went_on_is_kept(self):
        self.post(self.CHAIN, stdout=self.CHAIN_OUT)
        [item] = failures.load_pending(self.root)
        self.assertEqual(item["command"], "git log main -3 --oneline")
        self.stop()
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual(rec["what"], "`git log main` fails here: there is no branch or revision `main` here "
                                      "(branches: trunk)")
        self.assertIsNotNone(self.deny_reason("git log main -3"))

    def test_the_working_form_later_in_the_same_chain_is_learned(self):
        out = self.post("git log main -3 2>&1; git log trunk -3", stdout=UNKNOWN_MAIN + "\nabc123 subject\n")
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual(rec["what"], "Use `git log trunk -3`, not `git log main -3`: there is no branch or revision "
                                      "`main` here")
        self.assertIn("learned from the failure", out)

    def test_not_found_text_a_command_only_shows_is_no_failure(self):
        # The error is in a file, a grep result or another program's output, not from the part that names it.
        for command in ("cat notes.txt; git branch -a", "grep -r 'unknown revision' docs; echo done",
                        "echo main; cat notes.txt"):
            with self.subTest(command=command):
                self.post(command, stdout=self.CHAIN_OUT)
                self.assertEqual(failures.load_pending(self.root), [])

    def test_not_found_text_for_a_thing_that_exists_is_no_failure(self):
        subprocess.run(["git", "branch", "main"], cwd=self.root, check=True)
        self.post(self.CHAIN, stdout=self.CHAIN_OUT)
        self.assertEqual(failures.load_pending(self.root), [])

    def test_a_missing_script_inside_a_chain_is_kept(self):
        with open(os.path.join(self.root, "package.json"), "w") as f:
            json.dump({"scripts": {"test": "node t.js"}}, f)
        self.post("pnpm run lint 2>&1; echo exit $?",
                  stdout=' ERR_PNPM_NO_SCRIPT  Missing script: lint\nexit 0\n')
        [item] = failures.load_pending(self.root)
        self.assertEqual(item["command"], "pnpm run lint")

    def test_a_failure_record_with_no_missing_thing_is_never_denied(self):
        self.post("npm test", error=NPM_ERROR)
        self.post("pnpm test")
        self.assertIsNone(self.deny_reason("npm test"))


class RewordedFailureTest(unittest.TestCase):
    """Claude rewords a failure the plugin learned: the new record replaces it, and must still come back before the
    same mistake (the fable run of 04-failure, where Claude's record had the pattern "Bash:git log*main*")."""

    def setUp(self):
        LearnTest.setUp(self)
        git_repo(self.root)

    tearDown, post, pre = LearnTest.tearDown, LearnTest.post, LearnTest.pre

    def test_a_star_inside_a_word_is_a_gap_between_words(self):
        import scopes
        rec = store.new_record("failure", "x", tools=["Bash:git log*main*"])
        for command, want in (("git log main -3", True), ("git log -3 --oneline main", True),
                              ("git log trunk -3", False), ("git status", False)):
            with self.subTest(command=command):
                self.assertEqual(scopes.tool_matches(rec, "Bash", {"command": command}, []), want)
        self.assertEqual(store.implied_tasks(rec), ["log", "main"])

    def test_the_rewording_keeps_what_the_learned_record_came_back_on(self):
        self.post("git log -3 main", error=UNKNOWN_MAIN)
        self.post("git log -3 trunk", stdout="abc123 subject")
        [learned] = store.load_records(self.root, status="active")
        proc = run_hook("remember.py", None, self.root, stdin=json.dumps({
            "kind": "failure", "what": "This repo has no main branch (local or remote); the only branch is trunk, so "
                                       "use trunk where main is asked for",
            "why": "git log main fails with an unknown revision error because no branch named main exists",
            "source": {"who": "claude", "said": "fatal: ambiguous argument 'main': unknown revision or path not in "
                                                "the working tree."},
            "applies": {"tools": ["Bash:git log*main*"]}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        [rec] = store.load_records(self.root, status="active")
        self.assertNotEqual(rec["id"], learned["id"])
        self.assertEqual(store.get_record(self.root, learned["id"])["status"], "superseded")
        self.assertEqual(rec["applies"]["tools"], ["Bash:git log*main*"])  # the same pattern, written as a glob
        # It still comes back with the prompt, and the repeat is still denied.
        prompt = run_hook("prompt_submit.py", {"session_id": "next", "cwd": self.root,
                                               "hook_event_name": "UserPromptSubmit",
                                               "prompt": "Show me the last three commits on the main branch."},
                          self.root)
        self.assertIn(rec["id"], prompt.stdout)
        out = json.loads(self.pre("git log main -3", "next"))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("(branches: trunk)", out["permissionDecisionReason"])

    def test_a_rewording_about_another_command_keeps_the_learned_pattern_too(self):
        self.post("git log -3 main", error=UNKNOWN_MAIN)
        self.post("git log -3 trunk", stdout="abc123 subject")
        [learned] = store.load_records(self.root, status="active")
        rec, old = store.add_record(self.root, store.new_record("failure", "There is no main branch here, only trunk",
                                                                who="claude", tools=["Bash:git show main*"]),
                                    supersedes=learned["id"])
        self.assertEqual(old["id"], learned["id"])
        self.assertEqual(rec["applies"]["tools"], ["Bash:git show main*", "Bash:git log main*"])
        self.assertEqual(store.get_record(self.root, rec["id"])["applies"]["tools"], rec["applies"]["tools"])

    def test_a_never_rule_that_replaces_another_keeps_its_own_patterns(self):
        # A rule may narrow what it forbids on purpose: only failures carry the old patterns over.
        store.add_record(self.root, store.new_record("rule", "Never git push --force", who="person",
                                                     tools=["Bash:git push --force*"]))
        rec, old = store.add_record(self.root, store.new_record("rule", "Never git push --force to main",
                                                                who="person", tools=["Bash:git push --force* main"]))
        self.assertIsNotNone(old)
        self.assertEqual(rec["applies"]["tools"], ["Bash:git push --force* main"])


if __name__ == "__main__":
    unittest.main()
