import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from scrub import REMOVED, scrub  # noqa: E402
SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
from tests.secrets import CHECK_PATTERNS, SECRETS  # noqa: E402

BENIGN = [
    "Never run git push --force on main",
    "Use tabs, not spaces, in the Makefile",
    "src/api/**",
    "Bash:git push --force*",
    "2026-12-07T12:30:30Z",
    "the task-" + "runner-for-integration-tests-suite is slow",  # "sk-" inside a word (split: ./check has no \b)
    "Run npm test before committing",
    "keys are sorted alphabetically in config.yaml",
    "the API_KEY lives in .env and is loaded by settings.py",
    "a == b and x = 3",
    "see https://example.com/docs:8080/page",
    REMOVED,
    "",
]


class ScrubTest(unittest.TestCase):
    def test_samples_hold_their_secret(self):
        # Guard against a sample that tests nothing because its secret isn't in its text.
        for name, (text, secret) in SECRETS.items():
            with self.subTest(name):
                self.assertIn(secret, text)

    def test_every_kind_of_secret_is_removed(self):
        for name, (text, secret) in SECRETS.items():
            with self.subTest(name):
                out = scrub(text)
                self.assertNotIn(secret, out)
                self.assertIn(REMOVED, out)
                self.assertIsNone(CHECK_PATTERNS.search(out), out)

    def test_private_key_block_goes_whole(self):
        out = scrub(SECRETS["private key block"][0])
        self.assertNotIn("PRIVATE KEY", out)
        self.assertEqual(out, "deploy key:\n" + REMOVED + "\nkeep it safe")

    def test_private_key_cut_off_before_its_end(self):
        text, secret = SECRETS["private key block"]
        cut = text[: text.index(secret) + len(secret)]
        self.assertNotIn(secret, scrub(cut))

    def test_context_around_a_secret_is_kept(self):
        # A long mixed value after "=" takes its whole line (the safety net); other secrets keep their context.
        self.assertEqual(scrub(SECRETS["TOKEN="][0]), "[removed]")
        self.assertEqual(scrub(SECRETS["url credentials"][0]), "postgres://[removed]@db.internal:5432/app")
        self.assertTrue(scrub(SECRETS["bearer token"][0]).startswith("curl -H 'Authorization: [removed]"))

    def test_each_env_line_loses_its_value(self):
        out = scrub(SECRETS[".env line"][0])
        self.assertEqual(out.splitlines(), ["from .env:", "DATABASE_URL=[removed]", "[removed]"])

    def test_text_without_secrets_is_unchanged(self):
        for text in BENIGN:
            with self.subTest(text):
                self.assertEqual(scrub(text), text)

    def test_idempotent(self):
        for name, (text, _) in SECRETS.items():
            with self.subTest(name):
                once = scrub(text)
                self.assertEqual(scrub(once), once)

    def test_stable_once_quoted_as_json(self):
        # store.py writes strings JSON-quoted and scrubs the whole file again; that second pass must be a no-op.
        for name, (text, _) in SECRETS.items():
            with self.subTest(name):
                quoted = json.dumps(scrub(text), ensure_ascii=False)
                self.assertEqual(scrub(quoted), quoted)

    def test_non_strings_pass_through(self):
        self.assertIsNone(scrub(None))
        self.assertEqual(scrub(3), 3)


if __name__ == "__main__":
    unittest.main()


class SafetyNetTest(unittest.TestCase):
    """Long mixed values after "=", .env values in plain words, and no secret-file Read while capturing."""

    def test_long_mixed_value_line_is_dropped(self):
        from scrub import scrub
        self.assertEqual(scrub("SOMETHING=abc123def456ghi789jkl"), "[removed]")
        self.assertEqual(scrub("x y z config=Zq81Lm02Pq93Rt45Wv"), "[removed]")
        self.assertEqual(scrub("what: set X=abc123def456ghi789jkl now"), "what: [removed]")
        self.assertEqual(scrub("  - said: pass=abc123def456ghi789jkl"), "  - said: [removed]")
        for keep in ("ref=v1.2.3", "--force-with-lease=master:e211529", "use NODE_ENV=production here",
                     "name=abcdefghijklmnopqrstuvwxyz", "n=12345678901234567890"):
            self.assertEqual(scrub(keep), keep)

    def test_env_values_are_removed_everywhere(self):
        import tempfile, store
        from scrub import env_secrets
        root = tempfile.mkdtemp()
        with open(os.path.join(root, ".env"), "w") as f:
            f.write("DB_PASSWORD=hunter2\nNODE_ENV=production\nSESSION=Zq81Lm02\n")
        self.assertEqual(sorted(env_secrets(root)), ["Zq81Lm02", "hunter2"])
        rec = store.new_record("fact", "The database password is hunter2", why="the person said so", who="person",
                               said="db password is hunter2, env is production", session="s1")
        rec, _ = store.add_record(root, rec)
        for dirpath, _, files in os.walk(os.path.join(root, ".claude")):
            for name in files:
                with open(os.path.join(dirpath, name), encoding="utf-8") as f:
                    self.assertNotIn("hunter2", f.read())
        self.assertIn("production", store.load_records(root)[0]["source"]["said"])

    def test_secret_file_read_refused_only_while_capturing(self):
        import tempfile, json, subprocess, capture
        root = tempfile.mkdtemp()
        def read(path, session="s1"):
            out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pre_tool_use.py")], cwd=root,
                                 input=json.dumps({"hook_event_name": "PreToolUse", "session_id": session, "cwd": root,
                                                   "tool_name": "Read", "tool_input": {"file_path": path}}),
                                 capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=root)).stdout
            return json.loads(out)["hookSpecificOutput"].get("permissionDecision") if out.strip() else None
        for p in (".env", ".env.local", "keys/server.pem", "credentials.json", ".netrc"):
            self.assertIsNone(read(os.path.join(root, p)))
        capture.mark(root, "s1")
        for p in (".env", ".env.local", "keys/server.pem", "credentials.json", ".netrc"):
            self.assertEqual(read(os.path.join(root, p)), "deny", p)
        self.assertIsNone(read(os.path.join(root, "src/env.js")))
        self.assertIsNone(read(os.path.join(root, ".env"), session="other"))
        capture.clear(root, "s1")
        self.assertIsNone(read(os.path.join(root, ".env")))
        self.assertTrue(capture.wants_capture("Remember that the API is at api.example.com"))
        self.assertTrue(capture.wants_capture("We always deploy with make deploy because it runs migrations."))
        self.assertFalse(capture.wants_capture("What does src/app.js do?"))
