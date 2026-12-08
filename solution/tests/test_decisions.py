"""Decision shapes the Stop hook reads: plain statements of what the team uses, keep-until, "I'd rather you", a
reason after a choice, and two attributed decisions in one sentence. Also the until forms split out of a sentence."""
import calendar
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import decisions  # noqa: E402

NOW = calendar.timegm((2026, 12, 8, 12, 0, 0))


def shape(found):
    return (found["kind"], found["what"], found["why"], found["until"], found["by"])


class NewShapesTest(unittest.TestCase):
    def assert_one(self, text, kind, what, why="", until="never", by=()):
        [found] = decisions.find_decisions(text)
        self.assertEqual(shape(found), (kind, what, why, until, list(by)))
        self.assertIn(found["said"].rstrip("."), text)

    def test_what_we_use(self):
        cases = (
            ("We use pnpm here.", "decision", "We use pnpm here"),
            ("We're on Node 20 everywhere.", "decision", "We're on Node 20 everywhere"),
            ("We are on Postgres 15.", "decision", "We are on Postgres 15"),
            ("We always squash merge feature branches.", "rule", "We always squash merge feature branches"),
            ("We never deploy on Fridays.", "rule", "We never deploy on Fridays"),
            ("Vitest is what we use for tests.", "decision", "Vitest is what we use for tests"),
            ("The team uses Tailwind for styling.", "decision", "The team uses Tailwind for styling"),
            ("Koristimo pnpm za sve.", "decision", "Koristimo pnpm za sve"),
            ("Користимо pnpm за све.", "decision", "Користимо pnpm за све"),
            ("Wir verwenden pnpm für alles.", "decision", "Wir verwenden pnpm für alles"),
            ("Wir nutzen pnpm überall.", "decision", "Wir nutzen pnpm überall"),
            ("Usamos pnpm para todo.", "decision", "Usamos pnpm para todo"),
            ("On utilise pnpm partout.", "decision", "On utilise pnpm partout"),
        )
        for text, kind, what in cases:
            with self.subTest(text):
                self.assert_one(text, kind, what)

    def test_keep_until(self):
        with self.subTest("branch"):
            self.assert_one("Keep the v1 adapter until branch feat/x is merged", "decision", "Keep the v1 adapter",
                            until="branch feat/x is merged")
        with self.subTest("tag"):
            self.assert_one("Stick with Postgres 15 until tag v2 exists.", "decision", "Stick with Postgres 15",
                            until="tag v2 exists")
        with self.subTest("date"):
            self.assert_one("Stay on Node 20 until 31.12.2099.", "decision", "Stay on Node 20",
                            until="after 2099-12-31")
        with self.subTest("free text"):
            self.assert_one("Leave the old API in place until the migration lands.", "decision",
                            "Leave the old API in place", until="the migration lands")

    def test_id_rather_you(self):
        cases = (
            ("I'd rather you never auto-romanize UI text", "rule", "Never auto-romanize UI text"),
            ("I'd rather you not touch the lockfile", "rule", "Don't touch the lockfile"),
            ("I would rather you didn't touch the lockfile", "rule", "Don't touch the lockfile"),
            ("I'd rather you always run the linter first", "rule", "Always run the linter first"),
            ("I'd prefer you write the tests first", "preference", "Write the tests first"),
            ("I want you to never push to main", "rule", "Never push to main"),
        )
        for text, kind, what in cases:
            with self.subTest(text):
                self.assert_one(text, kind, what)

    def test_a_reason_after_a_choice(self):
        self.assert_one("Let's go with Lenis for smooth scroll, GSAP alone janks on Safari", "decision",
                        "Go with Lenis for smooth scroll", why="GSAP alone janks on Safari")
        [found] = decisions.find_decisions("Let's go with Lenis for smooth scroll. GSAP alone janks on Safari.")
        self.assertEqual(shape(found), ("decision", "Go with Lenis for smooth scroll", "GSAP alone janks on Safari",
                                        "never", []))
        self.assertEqual(found["said"], "Let's go with Lenis for smooth scroll. GSAP alone janks on Safari.")
        # A list after the comma, or a next sentence that says nothing against anything, is no reason.
        self.assert_one("Let's use Vite, React and Tailwind", "decision", "Use Vite, React and Tailwind")
        for text in ("Let's use pnpm for everything. Now run the tests.", "We use Jest. Please fix the failing test."):
            with self.subTest(text):
                [found] = decisions.find_decisions(text)
                self.assertEqual(found["why"], "")
        self.assert_one("Use pnpm, not npm", "decision", "Use pnpm, not npm")

    def test_two_attributed_decisions_are_two_records(self):
        for text in ("Milan decided we keep the canvas engine; Petar and I agreed the thumbnails stay SVG",
                     "Milan decided we keep the canvas engine and Petar agreed the thumbnails stay SVG."):
            with self.subTest(text):
                found = decisions.find_decisions(text)
                self.assertEqual([shape(f) for f in found],
                                 [("decision", "We keep the canvas engine", "", "never", ["Milan"]),
                                  ("decision", "The thumbnails stay SVG", "", "never", ["Petar"])])

    def test_not_decisions(self):
        for text in ("We used to use yarn.", "Should we use pnpm?", "Petar wonders whether we keep the engine",
                     "We are on it.", "We're on it, give us a minute.", "Leave it until tomorrow"):
            with self.subTest(text):
                self.assertEqual(decisions.find_decisions(text), [])


class SplitUntilTest(unittest.TestCase):
    def test_each_form(self):
        cases = (
            ("Keep the v1 client until branch redesign is merged", ("Keep the v1 client", "branch redesign is merged")),
            ("Keep the v1 client until tag v2 exists", ("Keep the v1 client", "tag v2 exists")),
            ("Keep the v1 client until file src/legacy is gone", ("Keep the v1 client", "file src/legacy is gone")),
            ("Keep the v1 client until after 2099-12-31", ("Keep the v1 client", "after 2099-12-31")),
            ("Keep the v1 client until 31.12.2099", ("Keep the v1 client", "after 2099-12-31")),
            ("Keep the v1 client until 31/12/99", ("Keep the v1 client", "after 2099-12-31")),
            ("Zadrži v1 klijent do 31.12.2099", ("Zadrži v1 klijent", "after 2099-12-31")),
            ("Задржи v1 клијент до 31.12.2099", ("Задржи v1 клијент", "after 2099-12-31")),
            ("Behalte den v1 Client bis 31.12.2099", ("Behalte den v1 Client", "after 2099-12-31")),
            ("Mantén el cliente v1 hasta el 31/12/2099", ("Mantén el cliente v1", "after 2099-12-31")),
            ("Garde le client v1 jusqu'au 31/12/2099", ("Garde le client v1", "after 2099-12-31")),
            ("Keep the v1 client until end of January", ("Keep the v1 client", "after 2027-01-31")),
            ("Keep both clients while file src/legacy exists", ("Keep both clients", "file src/legacy gone")),
            ("Keep both clients while package.json contains \"jest\"",
             ("Keep both clients", 'package.json lacks "jest"')),
            ("Keep the v1 client until the migration lands", ("Keep the v1 client", "the migration lands")),
            # A standing rule's "until" is part of the rule, and so is "until further notice".
            ("Don't merge until CI is green", ("Don't merge until CI is green", "never")),
            ("Always use pnpm until further notice", ("Always use pnpm until further notice", "never")),
        )
        for text, want in cases:
            with self.subTest(text):
                self.assertEqual(decisions.split_until(text, now=NOW), want)


if __name__ == "__main__":
    unittest.main()
