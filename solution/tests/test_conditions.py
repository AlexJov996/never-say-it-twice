"""Know when a rule stops applying: every form of the until condition, in a real folder and a real git repo."""
import calendar
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import conditions  # noqa: E402
from conditions import MET, NOT_MET, UNKNOWN  # noqa: E402

GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.com", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)


def git(root, *args):
    subprocess.run(("git",) + args, cwd=root, env=GIT_ENV, check=True, capture_output=True)


def commit(root, name, text="x"):
    path = os.path.join(root, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "add " + name)


class Case(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-cond-"))

    def tearDown(self):
        shutil.rmtree(self.root)

    def state(self, until, now=None):
        return conditions.evaluate(until, self.root, now=now).state

    def write(self, name, text=""):
        path = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)


class NeverAndDatesTest(Case):
    def test_never(self):
        for text in ("never", "", "  ", "Never", "until never", "forever"):
            self.assertEqual(self.state(text), NOT_MET, text)

    def test_after_a_date(self):
        day = calendar.timegm((2027, 1, 31, 0, 0, 0))
        for text in ("after 2027-01-31", "until after 2027-01-31", "after 2027/01/31", "after 31 January 2027",
                     "after Jan 31 2027", "after January 31, 2027"):
            with self.subTest(text=text):
                self.assertEqual(self.state(text, now=day + 3600), NOT_MET)  # 31 January itself still holds
                self.assertEqual(self.state(text, now=day + 86400 + 1), MET)
                self.assertEqual(self.state(text, now=day - 86400), NOT_MET)

    def test_after_a_time(self):
        at = calendar.timegm((2027, 1, 31, 9, 0, 0))
        self.assertEqual(self.state("after 2027-01-31T09:00:00Z", now=at - 1), NOT_MET)
        self.assertEqual(self.state("after 2027-01-31T09:00Z", now=at), MET)

    def test_a_past_date_is_met_now(self):
        self.assertEqual(self.state("after 2020-01-01"), MET)
        self.assertEqual(self.state("after 2999-01-01"), NOT_MET)

    def test_a_date_it_cannot_read_is_unknown(self):
        for text in ("after next week", "after the launch", "after 2027-13-45"):
            self.assertEqual(self.state(text), UNKNOWN, text)


class FileTest(Case):
    def test_exists_and_gone(self):
        self.assertEqual(self.state("file src/legacy exists"), NOT_MET)
        self.assertEqual(self.state("file src/legacy gone"), MET)
        os.makedirs(os.path.join(self.root, "src", "legacy"))
        for text in ("file src/legacy exists", "the folder src/legacy exists", "src/legacy exists",
                     "until `src/legacy` exists."):
            self.assertEqual(self.state(text), MET, text)
        for text in ("file src/legacy gone", "file src/legacy is gone", "src/legacy is removed",
                     "src/legacy has been deleted", "src/legacy no longer exists", "file src/legacy is missing"):
            self.assertEqual(self.state(text), NOT_MET, text)
        shutil.rmtree(os.path.join(self.root, "src", "legacy"))
        self.assertEqual(self.state("src/legacy is removed"), MET)

    def test_globs(self):
        self.assertEqual(self.state("file migrations/*.sql exists"), NOT_MET)
        self.write("migrations/001.sql")
        self.assertEqual(self.state("file migrations/*.sql exists"), MET)

    def test_gone_needs_a_path_or_the_word_file(self):
        # "until the migration is gone" names no file: reading it as one would retire the record at once
        self.assertEqual(self.state("until the migration is gone"), UNKNOWN)
        self.assertEqual(self.state("file migration gone"), MET)

    def test_paths_outside_the_project_are_unknown(self):
        for text in ("file ../outside gone", "file /etc/hosts exists", "file ~/x gone"):
            self.assertEqual(self.state(text), UNKNOWN, text)

    def test_contains_and_lacks(self):
        self.write("package.json", '{"devDependencies": {"vitest": "1.0.0"}}')
        cases = [('package.json contains "vitest"', MET), ("package.json contains vitest", MET),
                 ('file package.json has "jest"', NOT_MET), ('package.json lacks "jest"', MET),
                 ('package.json lacks "vitest"', NOT_MET), ("package.json does not contain 'jest'", MET),
                 ('package.json no longer contains "vitest"', NOT_MET), ('Makefile contains "x"', UNKNOWN),
                 ('Makefile lacks "x"', UNKNOWN)]
        for text, want in cases:
            self.assertEqual(self.state(text), want, text)


class GitTest(Case):
    def setUp(self):
        super().setUp()
        git(self.root, "init", "-q", "-b", "main")
        commit(self.root, "README.md")

    def test_branch_merged(self):
        git(self.root, "checkout", "-q", "-b", "redesign")
        self.assertEqual(self.state("branch redesign merged"), NOT_MET)  # no commits of its own yet
        commit(self.root, "new.txt")
        self.assertEqual(self.state("branch redesign merged"), NOT_MET)
        self.assertEqual(self.state("the redesign branch is merged"), NOT_MET)
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--no-ff", "-m", "Merge branch 'redesign'", "redesign")
        for text in ("branch redesign merged", "branch redesign is merged", "until branch `redesign` has been merged",
                     "the redesign branch is merged", "branch redesign merged into main"):
            self.assertEqual(self.state(text), MET, text)

    def test_a_deleted_branch_counts_by_its_merge_commit(self):
        git(self.root, "checkout", "-q", "-b", "feature/login")
        commit(self.root, "login.txt")
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--no-ff", "-m", "Merge branch 'feature/login'", "feature/login")
        git(self.root, "branch", "-q", "-d", "feature/login")
        self.assertEqual(self.state("branch feature/login merged"), MET)
        self.assertEqual(self.state("branch nowhere merged"), UNKNOWN)

    def test_a_fast_forward_merge(self):
        git(self.root, "checkout", "-q", "-b", "quick")
        commit(self.root, "q.txt")
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--ff-only", "quick")
        self.assertEqual(self.state("branch quick merged"), MET)

    def test_the_default_branch_itself_is_unknown(self):
        self.assertEqual(self.state("branch main merged"), UNKNOWN)

    def test_tag_exists(self):
        self.assertEqual(self.state("tag v2.0 exists"), NOT_MET)
        git(self.root, "tag", "v2.0")
        self.assertEqual(self.state("tag v2.0 exists"), MET)
        self.assertEqual(self.state("tag `v2.0` is created"), MET)

    def test_without_git_it_is_unknown(self):
        shutil.rmtree(os.path.join(self.root, ".git"))
        self.assertEqual(self.state("branch redesign merged"), UNKNOWN)
        self.assertEqual(self.state("tag v2.0 exists"), UNKNOWN)


class UnknownTest(Case):
    def test_unknown_text_is_never_met(self):
        for text in ("the moon is blue", "we ship v2", "the API is stable", "redesign is done", "Q3",
                     "branch", "file", "after", "contains x"):
            self.assertEqual(self.state(text), UNKNOWN, text)

    def test_opposite(self):
        self.assertEqual(conditions.opposite("file src/legacy exists"), "file src/legacy gone")
        self.assertEqual(conditions.opposite("until src/legacy is removed"), "file src/legacy exists")
        self.assertEqual(conditions.opposite('package.json contains "jest"'), 'package.json lacks "jest"')
        self.assertIsNone(conditions.opposite("after 2020-01-01"))
        self.assertIsNone(conditions.opposite("branch x merged"))


if __name__ == "__main__":
    unittest.main()
