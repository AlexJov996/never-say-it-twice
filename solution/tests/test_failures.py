"""Learn from what went wrong: a failing Bash command, then a different form that works."""
import json
import os
import shutil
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
        self.assertEqual(rec["what"], "Use `git log trunk -3 --oneline`, not `git log main -3 --oneline`")
        self.assertEqual(rec["applies"]["tools"], ["Bash:git log main*"])
        self.assertEqual(failures.load_pending(self.root), [])

    def test_the_working_form_last_after_semicolons(self):
        self.post("git log main -3", error="fatal: ambiguous argument 'main': unknown revision")
        self.post("git branch -a; echo '---'; git remote -v; echo '---'; git log trunk -3 --format='%h; %s'",
                  stdout="* trunk\n---\n---\nabc123; subject")
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["what"], "Use `git log trunk -3 --format=%h; %s`, not `git log main -3`")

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
        self.assertEqual(rec["what"], "Use `pnpm check:links`, not `pnpm run check-links`")
        self.assertIn("Missing script: check-links", rec["why"])


if __name__ == "__main__":
    unittest.main()
