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
        # Only the value goes: the words around it stay.
        self.assertEqual(scrub(SECRETS["TOKEN="][0]), "set TOKEN=[removed] before deploying")
        self.assertEqual(scrub(SECRETS["url credentials"][0]), "postgres://[removed]@db.internal:5432/app")
        self.assertTrue(scrub(SECRETS["bearer token"][0]).startswith("curl -H 'Authorization: [removed]"))

    def test_each_env_line_loses_its_value(self):
        out = scrub(SECRETS[".env line"][0])
        self.assertEqual(out.splitlines(), ["from .env:", "DATABASE_URL=[removed]", "DEBUG=[removed]"])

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

    def test_long_mixed_value_is_dropped_and_its_line_kept(self):
        from scrub import scrub
        self.assertEqual(scrub("SOMETHING=abc123def456ghi789jkl"), "SOMETHING=[removed]")
        self.assertEqual(scrub("x y z config=Zq81Lm02Pq93Rt45Wv"), "x y z config=[removed]")
        self.assertEqual(scrub("what: set X=abc123def456ghi789jkl now"), "what: set X=[removed] now")
        self.assertEqual(scrub("  - said: pass=abc123def456ghi789jkl"), "  - said: pass=[removed]")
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


class KeepTheRecordTest(unittest.TestCase):
    """A value that looks like a key loses the value only; a slug, host, path or version is no secret by shape."""

    def test_only_the_value_goes(self):
        self.assertEqual(scrub("use NEXT_PUBLIC_SITE=villagesite2026production for the host"),
                         "use NEXT_PUBLIC_SITE=[removed] for the host")
        self.assertEqual(scrub("NEXT_PUBLIC_SITE=villagesite2026production"), "NEXT_PUBLIC_SITE=[removed]")

    def test_a_slug_a_host_a_path_or_a_version_is_kept(self):
        for keep in ("GITHUB_REPO=example-org/village-site-2026", "API_HOST=api.example.org", "VERSION=2.0.1-beta.3",
                     "DOCS=./docs/guide", "see GITHUB_REPO=example-org/village-site-2026 for the code",
                     "the host is API_HOST=api.example.org here"):
            with self.subTest(keep):
                self.assertEqual(scrub(keep), keep)

    def test_the_name_rule_still_holds(self):
        self.assertEqual(scrub("TOKEN=abc"), "TOKEN=[removed]")
        for name in ("TOKEN", "SECRET", "API_KEY", "PASSWORD", "DB_PWD", "CREDENTIALS", "PRIVATE_KEY"):
            with self.subTest(name):
                self.assertEqual(scrub("use %s=api.example.org now" % name), "use %s=[removed] now" % name)

    def test_url_credentials_are_still_removed(self):
        user, password = "app", "madeup" + "pass1"
        url = "postgres" + "://" + user + ":" + password + "@" + "db.example.org:5432/village"
        for text in ("DATABASE_URL=" + url, "connect with DATABASE_URL=" + url + " today"):
            with self.subTest(text):
                out = scrub(text)
                self.assertNotIn(password, out)
                self.assertNotIn(user + ":", out)
                self.assertIn(REMOVED, out)
                self.assertIsNone(CHECK_PATTERNS.search(out), out)
        self.assertEqual(scrub("connect with DATABASE_URL=" + url + " today"),
                         "connect with DATABASE_URL=postgres://[removed]@db.example.org:5432/village today")

    def test_a_what_field_keeps_its_prefix_and_its_words(self):
        line = "what: From now on the host comes from NEXT_PUBLIC_SITE=villagesite2026production"
        self.assertEqual(scrub(line), "what: From now on the host comes from NEXT_PUBLIC_SITE=[removed]")
        self.assertEqual(scrub("what: GITHUB_REPO=example-org/village-site-2026"),
                         "what: GITHUB_REPO=example-org/village-site-2026")

    def test_a_saved_decision_keeps_its_words(self):
        import tempfile, store
        root = tempfile.mkdtemp()
        rec = store.new_record("decision", "From now on the host comes from NEXT_PUBLIC_SITE=villagesite2026production",
                               why="one place for the host", who="person",
                               said="the repo is GITHUB_REPO=example-org/village-site-2026", session="s1")
        store.add_record(root, rec)
        saved = store.load_records(root)[0]
        self.assertEqual(saved["what"], "From now on the host comes from NEXT_PUBLIC_SITE=[removed]")
        self.assertEqual(saved["source"]["said"], "the repo is GITHUB_REPO=example-org/village-site-2026")


class EnvFilesTest(unittest.TestCase):
    """Every .env and .env.* file in the project root is scanned, except the templates."""

    def root_with(self, files):
        import tempfile
        root = tempfile.mkdtemp()
        for name, text in files.items():
            with open(os.path.join(root, name), "w") as f:
                f.write(text)
        return root

    def test_env_dev_is_read_and_env_example_is_not(self):
        from scrub import env_secrets
        root = self.root_with({".env.dev": "A=1\nKEY=madeupvalue1234567890x\n", ".env.example": "KEY=changeme\n"})
        found = env_secrets(root)
        self.assertIn("madeupvalue1234567890x", found)
        self.assertNotIn("changeme", found)

    def test_a_local_variant_is_read_and_a_template_is_not(self):
        from scrub import env_secrets
        root = self.root_with({".env.ci.local": "CI_TOKEN=madeupci1234\n", ".env.template": "API_KEY=fillmein\n",
                               ".env.preview": "PREVIEW_SECRET=madeuppreview9\n", ".env.dist": "DB_PASSWORD=distvalue\n",
                               ".env.dev.sample": "DB_PASSWORD=samplevalue\n"})
        found = env_secrets(root)
        self.assertIn("madeupci1234", found)
        self.assertIn("madeuppreview9", found)
        for template_value in ("fillmein", "distvalue", "samplevalue"):
            self.assertNotIn(template_value, found)


class SecretFileTest(unittest.TestCase):
    def test_templates_are_no_secret_files(self):
        import capture
        for path in (".env", ".env.dev", ".env.local", "config/credentials.json", "keys/server.pem", ".netrc", ".envrc"):
            with self.subTest(path):
                self.assertTrue(capture.is_secret_file(path))
        for path in (".env.example", ".env.sample", ".env.template", ".env.dist", ".env.dev.example",
                     "credentials.example.json", "docs/.env.sample", "src/env.js"):
            with self.subTest(path):
                self.assertFalse(capture.is_secret_file(path))
