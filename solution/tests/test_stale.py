"""Know when a rule stops applying: the stale checker, retiring at session start, and the retire command."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import decisions  # noqa: E402
import stale  # noqa: E402
import store  # noqa: E402
from tests.test_conditions import commit, git  # noqa: E402
from tests.test_hooks import HookCase, read  # noqa: E402

MAKEFILE = "test:\n\tpython -m pytest\nbuild: deps\n\techo hi\n.PHONY: test build\n"
PACKAGE = '{"scripts": {"test": "node t.js", "lint": "eslint ."}}'


def refs(text, root="/nonexistent"):
    return [(r.kind, r.value) for r in stale.references(text, root)]


class ReferencesTest(unittest.TestCase):
    def test_commands_in_code_and_after_run(self):
        self.assertEqual(refs("run make test before pushing"), [("target", "test")])
        self.assertEqual(refs("Use `npm run lint` and `pnpm test`"), [("script", "lint"), ("script", "test")])
        self.assertEqual(refs("```\nmake build\nyarn e2e\n```"), [("target", "build"), ("script", "e2e")])
        self.assertEqual(refs("Use the command make check."), [("target", "check")])
        self.assertEqual(refs("$ npm test"), [("script", "test")])
        self.assertEqual(refs("then npm run build:prod"), [("script", "build:prod")])

    def test_english_is_not_a_command(self):
        for text in ("Make sure the API is up.", "npm is slow, so prefer pnpm.", "npm install is fine",
                     "Use `npm install` and `pnpm add x`", "make it fast", "We make releases on Fridays",
                     "Built with Node.js and Vue.js", "Use and/or CI/CD and TCP/IP", "`kind: failure`"):
            self.assertEqual(refs(text), [], text)

    def test_paths(self):
        self.assertEqual(refs("Deploy with `./scripts/deploy.sh staging` or `scripts/old.sh`."),
                         [("path", "scripts/deploy.sh"), ("path", "scripts/old.sh")])
        self.assertEqual(refs("Config is in `config/app.yml` and `.env`"), [("path", "config/app.yml"), ("path", ".env")])
        self.assertEqual(refs("see docs/guide.md, or ./check"), [("path", "docs/guide.md"), ("path", "check")])
        self.assertEqual(refs("not https://example.com/a/b.js, ~/x/y.py or /etc/hosts"), [])

    def test_a_folder_in_prose_counts_when_its_parent_is_there(self):
        root = tempfile.mkdtemp(prefix="nsit-refs-")
        try:
            os.makedirs(os.path.join(root, "src"))
            self.assertEqual(refs("The old code is in src/legacy and client/server is a team", root),
                             [("path", "src/legacy")])
        finally:
            shutil.rmtree(root)

    def test_a_record(self):
        rec = store.new_record("rule", "Keep `src/legacy` in sync with src/api", paths=["src/api/**"],
                               tools=["Bash:make deploy*", "Bash:psql*"], until="file src/legacy gone")
        # src/legacy is what until is about: its going away retires the record, it doesn't make it stale
        self.assertEqual([(r.kind, r.value) for r in stale.record_references(rec, "/nonexistent")],
                         [("path", "src/api"), ("target", "deploy")])


class MissingTest(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-stale-"))
        git(self.root, "init", "-q", "-b", "main")
        for name, text in (("Makefile", MAKEFILE), ("package.json", PACKAGE), (".gitignore", ".env\ndist/\n"),
                           ("scripts/deploy.sh", "x"), ("src/api/server.ts", "deploy-staging"), ("src/legacy/a.ts", "x")):
            commit(self.root, name, text)

    def tearDown(self):
        shutil.rmtree(self.root)

    def gone(self, text, project=None):
        project = project or stale.Project(self.root)
        return [s for _, s in stale.missing(stale.references(text, self.root), project)]

    def test_all_there(self):
        self.assertEqual(self.gone("run `make test`, `npm run lint`, `./scripts/deploy.sh`, src/api, `deploy-staging x`"), [])

    def test_a_renamed_make_target(self):
        commit(self.root, "Makefile", MAKEFILE.replace("test:", "check:").replace("test build", "check build"))
        self.assertEqual(self.gone("Always run make test before pushing."),
                         ['the make target "test" (for `make test`) is no longer there (targets now: build, check)'])

    def test_a_removed_script_and_package_json(self):
        self.assertIn('the package.json script "e2e" (for `pnpm e2e`) is no longer there',
                      self.gone("run `pnpm e2e`")[0])
        os.unlink(os.path.join(self.root, "package.json"))
        self.assertEqual(self.gone("run `npm test`"), ["package.json (for `npm test`) is no longer there"])

    def test_a_deleted_path(self):
        shutil.rmtree(os.path.join(self.root, "src", "legacy"))
        os.unlink(os.path.join(self.root, "scripts", "deploy.sh"))
        self.assertCountEqual(self.gone("Old code is in src/legacy; deploy with `scripts/deploy.sh`"),
                         ["src/legacy is no longer there", "scripts/deploy.sh is no longer there"])

    def test_a_renamed_path_names_what_git_renamed_it_to(self):
        commit(self.root, "docs/superpowers/stabla-uputstvo.md", "# Uputstvo\n\nKako se crta stablo porodice.\n")
        commit(self.root, "docs/superpowers/stabla-milic-uputstvo.md", "# Milić\n\nStablo porodice Milić.\n")
        git(self.root, "mv", "docs/superpowers/stabla-uputstvo.md", "docs/superpowers/brief.md")
        git(self.root, "commit", "-q", "-m", "rename")
        line = "Read `docs/superpowers/stabla-uputstvo.md` first"
        self.assertEqual(self.gone(line), ["docs/superpowers/stabla-uputstvo.md is no longer there (maybe "
                                           "docs/superpowers/brief.md?)"])
        git(self.root, "mv", "docs/superpowers/brief.md", "docs/superpowers/kratko.md")  # not committed yet
        self.assertEqual(self.gone("Read `docs/superpowers/brief.md` first"), [
            "docs/superpowers/brief.md is no longer there (maybe docs/superpowers/kratko.md?)"])

    def test_a_path_that_never_existed_is_not_stale(self):
        # a rule for a folder that is still to be made
        self.assertEqual(self.gone("New endpoints go in `src/api/v2/`"), [])

    def test_a_path_seen_by_an_earlier_check_is_stale_once_gone(self):
        seen = os.path.join(self.root, "seen.json")
        os.makedirs(os.path.join(self.root, "tmpdir"))
        first = stale.Project(self.root, seen_file=seen)
        self.assertEqual(self.gone("put scratch files in `tmpdir/`", first), [])  # untracked, but there
        first.save_seen()
        os.rmdir(os.path.join(self.root, "tmpdir"))
        self.assertEqual(self.gone("put scratch files in `tmpdir/`", stale.Project(self.root, seen_file=seen)),
                         ["tmpdir is no longer there"])

    def test_ignored_paths_are_never_stale(self):
        os.makedirs(os.path.join(self.root, "dist"))
        with open(os.path.join(self.root, "dist", "app.js"), "w") as f:
            f.write("x")
        git(self.root, "add", "-f", "dist/app.js")
        git(self.root, "commit", "-q", "-m", "dist")
        git(self.root, "rm", "-q", "--cached", "dist/app.js")
        shutil.rmtree(os.path.join(self.root, "dist"))  # in history, now gone: but git ignores it, so not stale
        self.assertEqual(self.gone("Never commit `.env` or `dist/app.js`"), [])

    def test_commands(self):
        self.assertEqual(self.gone("Run `git status` then `deploy-staging --fast`"), [])
        self.assertEqual(self.gone("Run `deploy-prod-xyz --now`"),
                         ['the command "deploy-prod-xyz" (for `deploy-prod-xyz --now`) is no longer there: not '
                          "installed, and nothing in the project mentions it"])

    def test_claude_md_lines(self):
        with open(os.path.join(self.root, "CLAUDE.md"), "w") as f:
            f.write("# Notes\n\nRun make test before pushing.\nThe API is in src/api.\n```\nmake lint\n```\n")
        found = stale.check_claude_md(self.root, stale.Project(self.root))
        self.assertEqual([(rel, n, line) for rel, n, line, _ in found], [("CLAUDE.md", 6, "make lint")])


class SessionStartLifecycleTest(HookCase):
    def setUp(self):
        super().setUp()
        git(self.root, "init", "-q", "-b", "main")
        for name, text in (("Makefile", MAKEFILE), ("src/legacy/old.ts", "x"), ("src/api/a.ts", "x")):
            commit(self.root, name, text)

    def start(self):
        return self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})

    def test_a_record_is_retired_when_its_until_comes_true(self):
        rec = self.add("Keep src/api and src/legacy in sync", kind="rule", paths=["src/legacy/**"],
                       until="file src/legacy gone")
        rule_file = os.path.join(self.root, ".claude", "rules", rec["id"] + ".md")
        out = self.start()
        self.assertNotIn("Retired", out)
        self.assertTrue(os.path.exists(rule_file))
        shutil.rmtree(os.path.join(self.root, "src", "legacy"))
        out = self.start()
        self.assertIn("Retired %s: Keep src/api and src/legacy in sync, because file src/legacy gone is now true."
                      % rec["id"], out)
        self.assertEqual(store.get_record(self.root, rec["id"])["status"], "retired")
        self.assertTrue(os.path.exists(store.record_path(self.root, rec["id"])))  # never deleted
        self.assertFalse(os.path.exists(rule_file))
        self.assertIn("retired %s: until file src/legacy gone: now true" % rec["id"],
                      read(os.path.join(self.root, ".claude", "memory", "log.md")))
        self.assertNotIn("Retired", self.start())  # said once

    def test_unknown_and_unmet_conditions_keep_the_record(self):
        a = self.add("Use the v1 client", until="the redesign ships")
        b = self.add("Freeze the schema", until="after 2999-01-01")
        self.start()
        for rec in (a, b):
            self.assertEqual(store.get_record(self.root, rec["id"])["status"], "active")

    def test_a_stale_record_is_flagged_and_can_be_kept_or_retired(self):
        rec = self.add("Run make test before every push", kind="rule")
        self.assertNotIn("Possibly stale", self.start())
        commit(self.root, "Makefile", MAKEFILE.replace("test:", "check:").replace("test build", "check build"))
        out = self.start()
        self.assertIn('Possibly stale: %s ("Run make test before every push"): the make target "test" (for `make '
                      "test`) is no longer there (targets now: build, check). Confirm or retire with "
                      "/never-say-it-twice:retire %s." % (rec["id"], rec["id"]), out)
        self.assertEqual(store.get_record(self.root, rec["id"])["status"], "stale")
        self.assertIn("Possibly stale", self.start())  # until the person decides

        listed = self.hook("retire.py")
        self.assertIn(rec["id"], listed)
        kept = self.hook("retire.py", args=[rec["id"] + " keep"])
        self.assertIn("Kept %s" % rec["id"], kept)
        self.assertEqual(store.get_record(self.root, rec["id"])["status"], "active")
        self.assertNotIn("Possibly stale", self.start())

        commit(self.root, "Makefile", MAKEFILE)  # back, then renamed again: a new stale finding is about test again
        retired = self.hook("retire.py", args=[rec["id"], "we", "use", "make", "check", "now"])
        self.assertIn("Retired %s: Run make test before every push (we use make check now)" % rec["id"], retired)
        self.assertEqual(store.get_record(self.root, rec["id"])["status"], "retired")

    def test_a_stale_record_comes_back_when_its_path_does(self):
        rec = self.add("API handlers stay thin", paths=["src/api/**"])
        self.start()
        shutil.move(os.path.join(self.root, "src", "api"), os.path.join(self.root, "api-moved"))
        self.assertIn("src/api is no longer there", self.start())
        self.assertEqual(store.get_record(self.root, rec["id"])["status"], "stale")
        shutil.move(os.path.join(self.root, "api-moved"), os.path.join(self.root, "src", "api"))
        self.assertNotIn("Possibly stale", self.start())
        self.assertEqual(store.get_record(self.root, rec["id"])["status"], "active")

    def test_a_folder_still_to_be_made_is_not_stale(self):
        rec = self.add("New endpoints go in src/api/v2", paths=["src/api/v2/**"])
        self.assertNotIn("Possibly stale", self.start())
        self.assertEqual(store.get_record(self.root, rec["id"])["status"], "active")

    def test_claude_md_is_flagged_but_never_changed(self):
        text = "# Project\n\nAlways run make test before pushing.\n"
        with open(os.path.join(self.root, "CLAUDE.md"), "w") as f:
            f.write(text)
        self.assertNotIn("Possibly stale", self.start())
        commit(self.root, "Makefile", MAKEFILE.replace("test:", "check:").replace("test build", "check build"))
        out = self.start()
        self.assertIn('Possibly stale: CLAUDE.md line 3 ("Always run make test before pushing."): the make target '
                      '"test" (for `make test`) is no longer there (targets now: build, check).', out)
        self.assertNotIn("Propose", out)  # the edit is in /never-say-it-twice:tidy
        self.assertIn('new: Always run make check before pushing.', self.hook("tidy.py"))
        self.assertEqual(read(os.path.join(self.root, "CLAUDE.md")), text)

    def test_the_seen_file_is_git_ignored(self):
        self.start()
        self.assertIn(".seen", read(os.path.join(self.root, ".claude", "memory", ".gitignore")))


class RetireCommandTest(HookCase):
    def test_unknown_id(self):
        rec = self.add("Use pnpm")
        out = run = self.hook_fails("retire.py", [rec["id"][:-1] + "x"])
        self.assertIn("No record", out)
        self.assertIn(rec["id"], run)

    def hook_fails(self, script, args):
        from tests.test_hooks import run_hook
        proc = run_hook(script, {}, self.root, args)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        return proc.stdout

    def test_retire_removes_the_rule_file_and_keeps_the_record(self):
        rec = self.add("No raw SQL in handlers", kind="rule", paths=["src/api/**"])
        rule_file = os.path.join(self.root, ".claude", "rules", rec["id"] + ".md")
        self.assertTrue(os.path.exists(rule_file))
        out = self.hook("retire.py", args=["%s moved to the ORM" % rec["id"]])
        self.assertIn("Retired %s" % rec["id"], out)
        self.assertFalse(os.path.exists(rule_file))
        self.assertTrue(os.path.exists(store.record_path(self.root, rec["id"])))
        self.assertNotIn(rec["id"], read(os.path.join(self.root, ".claude", "memory", "index.md")))
        self.assertIn("retired %s: moved to the ORM" % rec["id"], read(os.path.join(self.root, ".claude", "memory", "log.md")))
        self.assertIn("already retired", self.hook("retire.py", args=[rec["id"]]))


class RememberUntilTest(HookCase):
    def remember(self, until):
        out = self.hook("remember.py", stdin=None, args=()) if False else None
        from tests.test_hooks import run_hook
        proc = run_hook("remember.py", {}, self.root, stdin=json.dumps(
            {"kind": "rule", "what": "Keep both clients in sync", "until": until, "source": {"who": "person"}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rec_id = proc.stdout.split("saved ", 1)[1].split(" ", 1)[0]
        return proc.stdout, store.get_record(self.root, rec_id)

    def test_a_file_condition_already_true_is_turned_around(self):
        os.makedirs(os.path.join(self.root, "src", "legacy"))
        out, rec = self.remember("file src/legacy exists")
        self.assertEqual(rec["until"], "file src/legacy gone")
        self.assertIn('until "file src/legacy exists" is already true now, so it was saved as until '
                      '"file src/legacy gone"', out)

    def test_other_conditions_already_true_are_kept_with_a_warning(self):
        out, rec = self.remember("after 2020-01-01")
        self.assertEqual(rec["until"], "after 2020-01-01")
        self.assertIn("will be retired at the next session start", out)

    def test_a_condition_it_cannot_check_is_saved_with_a_note(self):
        out, rec = self.remember("the redesign ships")
        self.assertEqual(rec["until"], "the redesign ships")
        self.assertIn("until: the redesign ships: not checkable", out)
        out, rec = self.remember("file src/new exists")
        self.assertNotIn("until", out)  # a condition it checks, not yet true: nothing to say about it
        out, rec = self.remember("file src/old gone")  # already true, and not turned around: a warning
        self.assertEqual(rec["until"], "file src/old gone")
        self.assertIn("will be retired at the next session start", out)


class DecisionUntilTest(unittest.TestCase):
    def test_until_is_lifted_out_of_what(self):
        found = decisions.find_decisions("We decided to keep the v1 client until the redesign branch is merged, "
                                         "because v2 is not ready.")[0]
        self.assertEqual((found["what"], found["until"], found["why"]),
                         ("Keep the v1 client", "the redesign branch is merged", "v2 is not ready"))
        found = decisions.find_decisions("Always use pnpm until further notice.")[0]
        self.assertEqual((found["what"], found["until"]), ("Always use pnpm until further notice", "never"))


if __name__ == "__main__":
    unittest.main()
