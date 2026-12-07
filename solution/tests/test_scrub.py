import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from scrub import REMOVED, scrub  # noqa: E402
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
