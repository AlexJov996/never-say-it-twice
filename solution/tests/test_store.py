import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import scopes  # noqa: E402
import store  # noqa: E402
import tidy  # noqa: E402
from scrub import scrub  # noqa: E402
from tests.secrets import CHECK_PATTERNS, SECRETS  # noqa: E402
from tests.test_hooks import HookCase, run_hook  # noqa: E402

WHEN = "2026-12-07T12:30:30Z"


def rule(what, **kw):
    kw.setdefault("when", WHEN)
    kw.setdefault("session", "sess-1")
    return store.new_record(kw.pop("kind", "rule"), what, **kw)


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="nsit-")
        self.mem = store.memory_dir(self.root)

    def tearDown(self):
        shutil.rmtree(self.root)

    def read(self, *parts):
        with open(os.path.join(self.mem, *parts), encoding="utf-8") as f:
            return f.read()

    def all_files(self):
        for folder, _, names in os.walk(os.path.join(self.root, ".claude")):  # memory/ and the rules/ files
            for name in names:
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as f:
                    yield path, f.read()


class CreateTest(StoreCase):
    def test_creates_the_layout_inside_the_project(self):
        store.ensure_store(self.root)
        self.assertEqual(self.mem, os.path.join(self.root, ".claude", "memory"))
        self.assertTrue(os.path.isdir(os.path.join(self.mem, "records")))
        self.assertIn("No active records", self.read("index.md"))
        self.assertTrue(self.read("log.md").startswith("# Memory log"))

    def test_leaves_existing_files_alone(self):
        store.ensure_store(self.root)
        store.append_log(self.root, "added", "rule-x-1", "first")
        before = self.read("log.md")
        store.ensure_store(self.root)
        self.assertEqual(self.read("log.md"), before)

    def test_project_root_prefers_the_project_dir(self):
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.root}):
            self.assertEqual(store.project_root({"cwd": "/elsewhere"}), self.root)
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(store.project_root({"cwd": self.root}), self.root)


class RecordTest(StoreCase):
    def test_round_trip_keeps_every_field(self):
        rec = rule('Quote "this": a # hash, a colon: and ünïcödé\nsecond line \\ backslash',
                   why="true", who="person", said="  leading spaces and 'single' quotes",
                   paths=["src/api/**", "*.py"], tasks=["deploy", "release"], tools=["Bash:git push --force*", "Edit"],
                   until="the redesign branch is merged", enforce="block")
        rec["breaches"] = 3
        store.write_record(self.root, rec)
        self.assertEqual(store.get_record(self.root, rec["id"]), rec)

    def test_frontmatter_has_exactly_the_fields(self):
        rec = store.write_record(self.root, rule("Run the linter before committing"))
        text = self.read("records", rec["id"] + ".md")
        front = text.split("---")[1]
        keys = re.findall(r"^\s*([a-z_]+):", front, re.M)
        self.assertEqual(keys, ["id", "kind", "what", "why", "source", "who", "by", "when", "session", "said",
                                "applies", "paths", "tasks", "tools", "until", "status", "superseded_by",
                                "breaches", "enforce"])
        self.assertIn("# Run the linter before committing", text)

    def test_reads_a_hand_edited_record(self):
        os.makedirs(store.records_dir(self.root))
        with open(store.record_path(self.root, "pref-hand-1"), "w", encoding="utf-8") as f:
            f.write("---\nid: pref-hand-1\nkind: preference\nwhat: Short commit messages  # a comment\n"
                    "why: 'they''re easier to scan'\nsource:\n  who: person\n  when: '2026-12-01T09:00:00Z'\n"
                    "applies:\n  paths:\n    - docs/**\n    - README.md\n  tasks: [commit, release]\n"
                    "until: never\nstatus: active\nbreaches: 2\nenforce: remind\n---\nbody\n")
        rec = store.get_record(self.root, "pref-hand-1")
        self.assertEqual(rec["what"], "Short commit messages")
        self.assertEqual(rec["why"], "they're easier to scan")
        self.assertEqual(rec["applies"]["paths"], ["docs/**", "README.md"])
        self.assertEqual(rec["applies"]["tasks"], ["commit", "release"])
        self.assertEqual(rec["applies"]["tools"], [])
        self.assertEqual(rec["superseded_by"], "")
        self.assertEqual(rec["breaches"], 2)

    def test_rejects_bad_values(self):
        for change in ({"kind": "opinion"}, {"status": "maybe"}, {"enforce": "shout"}, {"breaches": -1},
                       {"until": ""}, {"what": "  "}, {"id": "../../etc/passwd"}, {"id": "Rule 1"}):
            with self.subTest(change):
                rec = rule("Use tabs")
                rec.update(change)
                with self.assertRaises(ValueError):
                    store.write_record(self.root, rec)
        for who in ("Alice", "alice@example.com", ""):
            with self.subTest(who=who):
                with self.assertRaises(ValueError):
                    rule("Use tabs", who=who)
        with self.assertRaises(ValueError):
            rule("Use tabs", when="yesterday")

    def test_load_skips_broken_files(self):
        good = store.write_record(self.root, rule("Use tabs in the Makefile"))
        with open(os.path.join(store.records_dir(self.root), "broken.md"), "w") as f:
            f.write("not a record")
        self.assertEqual([r["id"] for r in store.load_records(self.root)], [good["id"]])

    def test_update_field(self):
        rec = store.write_record(self.root, rule("Use tabs"))
        store.update_field(self.root, rec["id"], "applies.paths", ["Makefile"])
        store.update_field(self.root, rec["id"], "breaches", 1)
        got = store.get_record(self.root, rec["id"])
        self.assertEqual(got["applies"]["paths"], ["Makefile"])
        self.assertEqual(got["breaches"], 1)
        before = self.read("records", rec["id"] + ".md")
        with self.assertRaises(ValueError):
            store.update_field(self.root, rec["id"], "status", "maybe")
        with self.assertRaises(ValueError):
            store.update_field(self.root, rec["id"], "id", "rule-other")
        with self.assertRaises(KeyError):
            store.update_field(self.root, "rule-missing", "breaches", 1)
        self.assertEqual(self.read("records", rec["id"] + ".md"), before)


class LogAndIndexTest(StoreCase):
    def test_log_only_grows(self):
        store.ensure_store(self.root)
        store.append_log(self.root, "added", "rule-a-1", "first")
        first = self.read("log.md")
        store.append_log(self.root, "blocked", "rule-a-1", "git push --force\non main")
        second = self.read("log.md")
        self.assertTrue(second.startswith(first))
        last = second.splitlines()[-1]
        self.assertRegex(last, r"^- \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ blocked rule-a-1: git push --force on main$")
        with self.assertRaises(ValueError):
            store.append_log(self.root, "Bad Event", "rule-a-1")

    def test_index_lists_only_active_records(self):
        a = store.write_record(self.root, rule("Never force-push to main", tools=["Bash:git push --force*"]))
        b = store.write_record(self.root, rule("API payloads use snake_case", kind="decision", paths=["src/api/**"]))
        c = rule("Old rule")
        c["status"] = "retired"
        store.write_record(self.root, c)
        store.rebuild_index(self.root)
        lines = [l for l in self.read("index.md").splitlines() if l.startswith("- ")]
        self.assertEqual(lines, [
            "- [%s](records/%s.md) · decision · src/api/** · API payloads use snake_case · claude" % (b["id"], b["id"]),
            "- [%s](records/%s.md) · rule · Bash:git push --force*; task: push · Never force-push to main · claude"
            % (a["id"], a["id"]),
        ])


class SameSubjectTest(StoreCase):
    def add(self, what, **kw):
        return store.add_record(self.root, rule(what, **kw))

    def test_same_command_is_the_same_subject(self):
        old, _ = self.add("Never force-push to main", tools=["Bash:git push --force*"])
        cand = rule("Force-push only to your own feature branches", tools=["Bash:git push --force origin feature/*"])
        self.assertEqual(store.find_same_subject(self.root, cand)["id"], old["id"])

    def test_a_broader_command_about_something_else_is_not_the_same(self):
        self.add("Never force-push to main", tools=["Bash:git push --force*"])
        cand = rule("Run the test suite before any push", tools=["Bash:git push*"])
        self.assertIsNone(store.find_same_subject(self.root, cand))

    def test_identical_command_is_the_same_subject(self):
        old, _ = self.add("Never force-push to main", tools=["Bash:git push --force*"])
        cand = rule("Force-pushing is fine after review", tools=["Bash:git  push --force"])
        self.assertEqual(store.find_same_subject(self.root, cand)["id"], old["id"])

    def test_same_path_and_topic(self):
        old, _ = self.add("Indent with tabs", paths=["Makefile"])
        cand = rule("Indent with spaces", paths=["./Makefile"])
        self.assertEqual(store.find_same_subject(self.root, cand)["id"], old["id"])

    def test_same_topic_everywhere(self):
        old, _ = self.add("Run the integration tests with docker compose")
        cand = rule("Integration tests run with podman compose now")
        self.assertEqual(store.find_same_subject(self.root, cand)["id"], old["id"])

    def test_different_things_dont_match(self):
        self.add("Never edit generated migrations")
        self.add("Indent with tabs", paths=["Makefile"])
        for cand in (rule("Never edit vendored code"), rule("Indent with tabs", paths=["src/**"]),
                     rule("Use pnpm for installs", tools=["Bash:pnpm install*"])):
            with self.subTest(cand["what"]):
                self.assertIsNone(store.find_same_subject(self.root, cand))

    def test_a_swapped_choice_is_the_same_decision(self):
        old, _ = self.add("Use npm for installs", kind="decision")
        self.assertEqual(store.find_same_subject(self.root, rule("Use pnpm for installs", kind="decision"))["id"],
                         old["id"])

    def test_a_swapped_word_in_a_rule_is_a_different_rule(self):
        self.add("Never edit migrations")
        self.add("Keep the alpha files tidy")
        self.assertIsNone(store.find_same_subject(self.root, rule("Never edit vendor")))
        self.assertIsNone(store.find_same_subject(self.root, rule("Keep the bravo files tidy")))

    def test_ignores_records_that_are_not_active(self):
        old, _ = self.add("Indent with tabs", paths=["Makefile"])
        store.retire(self.root, old["id"], "Makefile was removed", status="stale")
        self.assertIsNone(store.find_same_subject(self.root, rule("Indent with spaces", paths=["Makefile"])))

    def test_add_supersedes_instead_of_duplicating(self):
        old, _ = self.add("Indent with tabs", paths=["Makefile"])
        new, replaced = self.add("Indent with spaces", paths=["Makefile"])
        self.assertEqual(replaced["id"], old["id"])
        got = store.get_record(self.root, old["id"])
        self.assertEqual((got["status"], got["superseded_by"]), ("superseded", new["id"]))
        index = self.read("index.md")
        self.assertIn(new["id"], index)
        self.assertNotIn(old["id"], index)
        log = self.read("log.md")
        self.assertIn("added " + new["id"], log)
        self.assertIn("superseded %s: by %s" % (old["id"], new["id"]), log)

    def test_add_can_name_what_it_supersedes(self):
        old, _ = self.add("Deploy on Fridays is fine")
        new, replaced = store.add_record(self.root, rule("No releases at the end of the week"), supersedes=old["id"])
        self.assertEqual(replaced["id"], old["id"])

    def test_same_id_again_updates_the_record(self):
        a, _ = self.add("Use tabs in the Makefile")
        again = dict(a, why="make needs real tabs")
        b, replaced = store.add_record(self.root, again)
        self.assertEqual((b["id"], replaced), (a["id"], None))
        self.assertEqual([r["why"] for r in store.load_records(self.root)], ["make needs real tabs"])
        self.assertIn("updated " + a["id"], self.read("log.md"))


class NoSecretReachesDiskTest(StoreCase):
    """Plant every kind of secret in every text field of a record, and in the log, and look at every byte written."""

    def assert_clean(self):
        for path, text in self.all_files():
            for name, (_, secret) in SECRETS.items():
                self.assertNotIn(secret, text, "%s reached %s" % (name, path))
            self.assertIsNone(CHECK_PATTERNS.search(text), path)
            self.assertEqual(scrub(text), text, path)

    def test_each_secret_in_every_field(self):
        rules_seen = False
        for name, (text, _) in SECRETS.items():
            with self.subTest(name):
                rec = rule("Note " + text, why="because " + text, said=text, who="person",
                           paths=["src/" + text], tasks=[text], tools=["Bash:" + text], until="until " + text,
                           session=text)
                rec, _ = store.add_record(self.root, rec)
                rules_seen = rules_seen or os.path.exists(os.path.join(store.rules_dir(self.root), rec["id"] + ".md"))
                store.update_field(self.root, rec["id"], "why", "later: " + text)
                store.append_log(self.root, "blocked", rec["id"], text)
                store.retire(self.root, rec["id"], "dropped: " + text)
                self.assertIsNotNone(store.get_record(self.root, rec["id"]), "record no longer reads back")
        self.assertTrue(rules_seen, "no rule file was written, so rules/ wasn't checked")
        self.assert_clean()

    def test_all_secrets_in_one_record(self):
        everything = "\n".join(text for text, _ in SECRETS.values())
        rec, _ = store.add_record(self.root, rule(everything, why=everything, said=everything, who="person"))
        self.assertIsNotNone(store.get_record(self.root, rec["id"]))
        self.assert_clean()



class WeakReasonTest(StoreCase):
    """remember.py says so when a why doesn't tell what goes wrong without the rule; the record is saved anyway."""

    def rec(self, what, why, kind="rule"):
        return store.new_record(kind, what, why=why, who="person")

    def test_weak_reasons(self):
        import remember
        what = "Never edit generated API clients by hand"
        for why in ("", "consistency", "Convention.", "it's best practice", "cleaner", "for consistency",
                    "standard", "generated API clients are never edited by hand",
                    "the user asked", "the user asked for it", "it happened twice", "they said so"):
            with self.subTest(why=why):
                note = remember.reason_note(self.rec(what, why))
                self.assertIn("what goes wrong without", note)

    def test_real_reasons_and_other_kinds(self):
        import remember
        what = "Never edit generated API clients by hand"
        for why in ("the generator overwrites them on every build",
                    "consistency: two styles broke the codegen diff last month",
                    "the user asked, because a hand edit shipped a broken client"):
            with self.subTest(why=why):
                self.assertEqual(remember.reason_note(self.rec(what, why)), "")
        self.assertEqual(remember.reason_note(self.rec("Use `pnpm test`, not `npm test`", "", kind="failure")), "")
        self.assertEqual(remember.reason_note(self.rec("The API lives in src/api", "", kind="fact")), "")

    def test_remember_prints_it_and_saves_the_record(self):
        import subprocess
        import json
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "remember.py")
        record = json.dumps({"kind": "rule", "what": "Never edit generated clients by hand", "why": "consistency",
                             "source": {"who": "person"}})
        proc = subprocess.run([sys.executable, script], input=record, capture_output=True, text=True,
                              env=dict(os.environ, CLAUDE_PROJECT_DIR=self.root), cwd=self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("what goes wrong without", proc.stdout)
        self.assertEqual(len(store.load_records(self.root)), 1)


class ImpliedTasksTest(unittest.TestCase):
    """A failure record Claude saves with only command patterns comes back with the prompt, before the command."""

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-tasks-"))

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_a_failure_saved_with_only_tools_gets_task_words(self):
        rec = store.new_record("failure", "There is no main branch here; use trunk", who="claude",
                               tools=["Bash:git log main*", "Bash:git diff main*", "Bash:git log --oneline*"])
        rec, _ = store.add_record(self.root, rec)
        self.assertEqual(rec["applies"]["tasks"], ["log", "main", "diff"])
        self.assertEqual(store.get_record(self.root, rec["id"])["applies"]["tasks"], ["log", "main", "diff"])
        self.assertTrue(scopes.task_matches(rec, "Show me the last three commits on the main branch."))

    def test_other_records_and_given_words_are_left_alone(self):
        for rec in (store.new_record("rule", "Use pnpm", tools=["Bash:pnpm*"]),
                    store.new_record("failure", "Use pnpm test", tools=["Bash:npm test*"], tasks=["tests"]),
                    store.new_record("failure", "Run psql via make", tools=["Bash:psql*"], paths=["db/**"]),
                    store.new_record("failure", "Edit the source, not the build", tools=["Edit:dist/**"])):
            with self.subTest(what=rec["what"]):
                want = list(rec["applies"]["tasks"])
                self.assertEqual(store.add_record(self.root, rec)[0]["applies"]["tasks"], want)


    # A never-rule about a command comes back on the prompt that names it, with its subcommand and argument words.

    def test_a_never_rule_with_a_bash_pattern_gets_its_subcommand(self):
        rec = store.new_record("rule", "Never git push --force in this repo", who="person",
                               tools=["Bash:git push --force*"])
        self.assertEqual(store.implied_tasks(rec), ["push"])
        rec, _ = store.add_record(self.root, rec)
        self.assertEqual(rec["applies"]["tasks"], ["push"])
        self.assertEqual(store.get_record(self.root, rec["id"])["applies"]["tasks"], ["push"])

    def test_a_never_rule_that_names_a_command_gets_its_words(self):
        self.assertEqual(store.implied_tasks(store.new_record("rule", "Never run git stash in this repo")), ["stash"])
        self.assertEqual(store.implied_tasks(store.new_record("rule", "Never force-push to main")), ["push", "main"])

    def test_a_project_wide_never_rule_stays_project_wide(self):
        # Its words are matched at prompt time; written into applies.tasks they would make it scoped, and it would
        # no longer be shown at session start.
        rec, _ = store.add_record(self.root, store.new_record("rule", "Never run git stash in this repo"))
        self.assertEqual(rec["applies"]["tasks"], [])
        self.assertFalse(scopes.is_scoped(rec))

    def test_a_failure_record_keeps_what_it_had(self):
        given = store.new_record("failure", "Use pnpm test", tools=["Bash:npm test*"], tasks=["tests"])
        self.assertEqual(store.implied_tasks(given), [])
        plain = store.new_record("failure", "Use trunk", tools=["Bash:git log main*"])
        self.assertEqual(store.implied_tasks(plain), ["log", "main"])

    def test_a_positive_rule_gets_nothing(self):
        for rec in (store.new_record("rule", "Use pnpm"), store.new_record("rule", "Use pnpm", tools=["Bash:pnpm*"])):
            with self.subTest(tools=rec["applies"]["tools"]):
                self.assertEqual(store.implied_tasks(rec), [])

    def test_records_saved_before_get_their_words_once(self):
        rec = store.new_record("rule", "Never git push --force in this repo", who="person",
                               tools=["Bash:git push --force*"])
        store.ensure_store(self.root)
        store._write_text(store.record_path(self.root, rec["id"]), store.render_record(rec))  # as an older version
        self.assertEqual(store.get_record(self.root, rec["id"])["applies"]["tasks"], [])
        self.assertEqual(store.fill_implied_tasks(self.root), [rec["id"]])
        self.assertEqual(store.get_record(self.root, rec["id"])["applies"]["tasks"], ["push"])
        self.assertEqual(store.fill_implied_tasks(self.root), [])
        with open(os.path.join(store.memory_dir(self.root), "log.md"), encoding="utf-8") as f:
            self.assertEqual(f.read().count("updated %s" % rec["id"]), 1)


def group_of(word):
    """The index in store.ALTERNATIVES of the group that holds word."""
    return next(i for i, (group, _) in enumerate(store.ALTERNATIVES) if word in group)


class ChoiceWordsTest(unittest.TestCase):
    """A member of a group of alternatives is a choice only when the sentence is about choosing it, not when it
    heads a command, names a file, or sits in backticks with other words."""

    def test_a_sentence_about_choosing_reads_the_choice(self):
        pm, runner, orm = group_of("pnpm"), group_of("vitest"), group_of("drizzle")
        cases = (
            ("Use pnpm, not npm.", {pm: ({"pnpm"}, {"npm"})}),
            ("| Package manager | pnpm |", {pm: ({"pnpm"}, set())}),
            ("Package manager: pnpm", {pm: ({"pnpm"}, set())}),
            ("We use pnpm here.", {pm: ({"pnpm"}, set())}),
            ("Prefer vitest over jest", {runner: ({"vitest"}, {"jest"})}),
            ("Switch to drizzle", {orm: ({"drizzle"}, set())}),
            ("pnpm only.", {pm: ({"pnpm"}, set())}),
            ("Test runner: vitest", {runner: ({"vitest"}, set())}),
        )
        for text, want in cases:
            with self.subTest(text):
                self.assertEqual(store.choices(text), want)

    def test_a_command_a_path_or_a_quoted_phrase_is_no_choice(self):
        for text in ("Never run `pnpm db:push` here.",
                     "Keep the Prisma schema in `prisma/schema.prisma`.",
                     "`pnpm test` runs Vitest (`tests/**`).",
                     "1. `pnpm exec tsc --noEmit` passes",
                     "Run `docker compose up` for the db",
                     "Edit `vitest.config.ts` for coverage",
                     "See docker-compose.yml",
                     "The `.prettierrc` holds the style",
                     "Run prettier --write on src"):
            with self.subTest(text):
                self.assertEqual(store.choices(text), {})

    def test_choice_relation(self):
        self.assertIsNone(store.choice_relation("Never run `pnpm db:push` here.",
                                                "Always run `pnpm check:links` before pushing.", tidy.choices))
        self.assertEqual(store.choice_relation("Never use npm, use pnpm", "We use pnpm now"), "same")
        self.assertEqual(store.choice_relation("Never use npm", "use npm for installs"), "conflict")

    def test_a_table_value_may_have_more_cells_or_a_version(self):
        pm, runner, db = group_of("pnpm"), group_of("vitest"), group_of("postgres")
        for text, want in (("| Package manager | pnpm | v9 |", {pm: ({"pnpm"}, set())}),
                           ("| Tests | vitest | unit + integration |", {runner: ({"vitest"}, set())}),
                           ("| Database | PostgreSQL 16 |", {db: ({"postgres"}, set())}),
                           ("- Package manager: pnpm (v9)", {pm: ({"pnpm"}, set())})):
            with self.subTest(text):
                self.assertEqual(store.choices(text), want)

    def test_a_negation_earlier_in_the_phrase_rejects_a_tool_it_names(self):
        pm = group_of("pnpm")
        self.assertEqual(store.choices("Never install packages with npm"), {pm: (set(), {"npm"})})
        self.assertEqual(store.choices("Use pnpm instead of npm or yarn"), {pm: ({"pnpm"}, {"npm", "yarn"})})

    def test_each_line_is_its_own_sentence(self):
        self.assertEqual(store.choices("Use pnpm\nRun tests with jest"),
                         {group_of("pnpm"): ({"pnpm"}, set()), group_of("jest"): ({"jest"}, set())})


class CommandsAreNotChoicesTest(StoreCase):
    def test_rules_about_different_commands_of_one_program_are_different_subjects(self):
        db_push = rule("Never run `pnpm db:push` here.")
        for other in (rule("Always run `pnpm check:links` before pushing."),
                      rule("Run `pnpm test` before every commit."),
                      rule("Use pnpm, never npm.")):
            with self.subTest(other["what"]):
                self.assertEqual(store.same_subject_score(db_push, other), 0.0)
                self.assertEqual(store.same_subject_score(other, db_push), 0.0)
        cases = ((rule("Never use `prisma db push` on production."),
                  rule("Keep the Prisma schema in `prisma/schema.prisma`.")),
                 (rule("Never run pnpm db:push"), rule("Never run pnpm test --watch")))
        for a, b in cases:
            with self.subTest(a=a["what"], b=b["what"]):
                self.assertEqual(store.same_subject_score(a, b), 0.0)
                self.assertEqual(store.same_subject_score(b, a), 0.0)

    def test_one_command_written_two_ways_is_still_one_subject(self):
        for a, b in (("Run `pnpm test` before committing", "Before committing, always run `pnpm run test`"),
                     ("Use `pnpm add -D` for dev dependencies", "Install dev dependencies with `pnpm add --save-dev`"),
                     ("Never run `git push --force`", "Don't `git push -f` to main")):
            with self.subTest(a=a, b=b):
                self.assertGreater(store.same_subject_score(rule(a), rule(b)), 0)

    def test_a_swapped_choice_and_a_swapped_word_are_unchanged(self):
        self.assertEqual(store.same_subject_score(rule("Use yarn", kind="decision"),
                                                  rule("Use pnpm now", kind="decision")), 0.9)
        self.assertEqual(store.same_subject_score(rule("never edit migrations"), rule("never edit vendor")), 0.0)

    def test_a_rule_about_another_command_supersedes_nothing(self):
        first, _ = store.add_record(self.root, rule("Never run `pnpm db:push` here.", who="person"))
        second, replaced = store.add_record(self.root, rule("Always run `pnpm check:links` before pushing.",
                                                            who="person"))
        self.assertIsNone(replaced)
        active = {r["id"] for r in store.load_records(self.root, status="active")}
        self.assertEqual(active, {first["id"], second["id"]})
        index = self.read("index.md")
        self.assertIn(first["id"], index)
        self.assertIn(second["id"], index)


# (older record, newer record, True when the newer one replaces the older). One word is swapped in each pair: only
# a swapped value (a number, a member of one ALTERNATIVES group, a polarity pair, or a word a choosing verb picks)
# is the same subject said again; any other swapped word is another thing the record is about.
SWAPPED = (
    ("Never edit migrations by hand", "Never edit vendor by hand", False),
    ("Never edit wiki/families by hand", "Never edit wiki/letopis by hand", False),
    ("Keep the originals in public/photos", "Keep the originals in public/drafts", False),
    ("Always run `pnpm check:links` before pushing", "Always run `pnpm check:families` before pushing", False),
    ("Deploy to staging with the release script", "Deploy to production with the release script", False),
    ("Family pages need a sources section", "Concept pages need a sources section", False),
    ("Never edit folder-1 by hand", "Never edit folder-2 by hand", False),
    ("Keep the hero image on the home page", "Keep the hero image on the about page", False),
    ("Use tabs in wiki files", "Use spaces in wiki files", True),
    ("Use 2 spaces", "Use 4 spaces", True),
    ("Always run tests before pushing", "Never run tests before pushing", True),
    ("Use npm for installs", "Use pnpm for installs", True),
    ("Don't edit wiki/families by hand", "Never edit wiki/families by hand", True),  # no subject word swapped
)


class SwappedWordTest(unittest.TestCase):
    def test_a_swapped_word_is_the_same_subject_only_when_it_is_a_value(self):
        for old_what, new_what, replaces in SWAPPED:
            for kind in ("rule", "decision"):
                with self.subTest(old=old_what, new=new_what, kind=kind):
                    root = tempfile.mkdtemp(prefix="nsit-")
                    try:
                        old, _ = store.add_record(root, rule(old_what, kind=kind))
                        new, replaced = store.add_record(root, rule(new_what, kind=kind, when="2026-12-07T13:00:00Z"))
                        status = store.get_record(root, old["id"])["status"]
                        if replaces:
                            self.assertEqual((replaced or {}).get("id"), old["id"])
                            self.assertEqual(status, "superseded")
                        else:
                            self.assertIsNone(replaced)
                            self.assertEqual(status, "active")
                            self.assertEqual(store.get_record(root, new["id"])["status"], "active")
                    finally:
                        shutil.rmtree(root)

    def test_a_token_with_a_digit_is_a_subject_word_of_its_own(self):
        for text, words in (("Never edit folder-1 by hand", {"folder-1", "edit", "hand"}),
                            ("Pin the API to v2", {"pin", "api", "v2"}),
                            ("The dev server listens on 3001", {"dev", "server", "listen", "3001"}),
                            ("Freeze deploys until 2026-12-08", {"freeze", "deploy", "until", "2026-12-08"})):
            with self.subTest(text=text):
                self.assertEqual(store.subject_words(text), words)


class FindRootTest(unittest.TestCase):
    """The folder Claude was started in is the project when it plainly is one; only a bare subfolder walks up."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="nsit-find-root-"))
        self.outer = os.path.join(self.tmp, "outer")
        os.makedirs(os.path.join(self.outer, ".git"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def touch(self, *parts):
        os.makedirs(os.path.join(self.tmp, *parts[:-1]), exist_ok=True)
        with open(os.path.join(self.tmp, *parts), "w", encoding="utf-8") as f:
            f.write("# A project\n")

    def test_a_project_without_git_inside_another_checkout_is_its_own_root(self):
        self.touch("outer", "scenarios", "job1", "project", "CLAUDE.md")
        project = os.path.join(self.outer, "scenarios", "job1", "project")
        self.assertEqual(store.find_root(project), project)

    def test_a_subfolder_with_no_project_marker_resolves_to_the_repository_top(self):
        sub = os.path.join(self.outer, "web", "src")
        os.makedirs(sub)
        self.assertEqual(store.find_root(sub), self.outer)

    def test_a_plain_folder_with_claude_md_and_no_git_is_its_own_root(self):
        self.touch("plain", "CLAUDE.md")
        plain = os.path.join(self.tmp, "plain")
        self.assertEqual(store.find_root(plain), plain)


class FreeTextUntilTest(HookCase):
    """An until the plugin cannot check ("when the admin ships") is kept as written: remember says so, session start
    lists the record with it, and nothing retires it or marks it stale."""

    def remember(self, until, what="Keep the v1 adapter for the admin"):
        proc = run_hook("remember.py", {}, self.root, stdin=json.dumps(
            {"kind": "decision", "what": what, "why": "the admin still calls it", "until": until,
             "source": {"who": "person"}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rec_id = proc.stdout.split("saved ", 1)[1].split(" ", 1)[0]
        return proc.stdout, store.get_record(self.root, rec_id)

    def test_free_text_is_kept_and_listed(self):
        out, rec = self.remember("when the admin ships")
        self.assertEqual(rec["until"], "when the admin ships")
        self.assertIn("until: when the admin ships: not checkable; the record will be listed at session start with "
                      "that condition until you retire it", out)
        start = self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertIn("until: when the admin ships", start)
        self.assertEqual(store.get_record(self.root, rec["id"])["status"], "active")
        self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertEqual(store.get_record(self.root, rec["id"])["status"], "active")

    def test_a_date_is_saved_as_after_the_date(self):
        out, rec = self.remember("do 31.12.2099")
        self.assertEqual(rec["until"], "after 2099-12-31")
        self.assertIn('saved as until "after 2099-12-31"', out)
        year = time.gmtime().tm_year
        month_end = "%d-01-31" % (year if time.gmtime().tm_yday <= 31 else year + 1)
        out, rec = self.remember("end of January", what="Keep the v2 adapter for the admin")
        self.assertEqual(rec["until"], "after " + month_end)


if __name__ == "__main__":
    unittest.main()
