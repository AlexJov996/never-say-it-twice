"""Keep the instructions clean: one active record per subject, and tidy's findings and proposals for CLAUDE.md."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import hooklib  # noqa: E402
import store  # noqa: E402
import tidy  # noqa: E402
from tests.test_conditions import commit, git  # noqa: E402
from tests.test_hooks import HookCase, read, run_hook  # noqa: E402

CLAUDE_MD = """# Acme web

## Setup
- Use yarn to install dependencies.
- Never commit directly to main; open a pull request.

## Code style
- Use TypeScript for all new files.
- Indent with 2 spaces.

## Testing
- Don't use snapshot tests for components.
- Snapshot tests are fine for API payloads.
"""


class TidyCase(HookCase):
    def claude_md(self, text=CLAUDE_MD, rel="CLAUDE.md"):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path

    def decide(self, what, **kw):
        return self.add(what, kind=kw.pop("kind", "decision"), **kw)

    def report(self):
        return self.hook("tidy.py")

    def pre(self, tool, tool_input):
        proc = run_hook("pre_tool_use.py", {"session_id": "s", "cwd": self.root, "tool_name": tool,
                                            "tool_input": tool_input}, self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"] if proc.stdout.strip() else {}


class OneActiveRecordPerSubjectTest(TidyCase):
    def test_two_records_on_one_subject_leave_one_active(self):
        old = self.decide("Use yarn for installs")
        new = self.decide("Use pnpm for installs")
        active = store.load_records(self.root, status="active")
        self.assertEqual([r["id"] for r in active], [new["id"]])
        old = store.get_record(self.root, old["id"])
        self.assertEqual((old["status"], old["superseded_by"]), ("superseded", new["id"]))
        log = read(os.path.join(self.root, ".claude", "memory", "log.md"))
        self.assertIn("added %s: decision: Use pnpm for installs (replaces %s)" % (new["id"], old["id"]), log)
        self.assertIn("superseded %s: by %s: Use pnpm for installs" % (old["id"], new["id"]), log)

    def test_alternatives_with_no_word_in_common_are_one_subject(self):
        old = self.decide("We install packages with yarn")
        new = self.decide("Use pnpm, not npm")
        self.assertEqual(store.get_record(self.root, old["id"])["status"], "superseded")
        self.assertEqual(store.get_record(self.root, new["id"])["status"], "active")

    def test_a_failure_about_a_command_does_not_replace_a_decision(self):
        decision = self.decide("Use pnpm, not npm")
        self.add("Use `pnpm test`, not `npm test`", kind="failure", tools=["Bash:npm test*"], who="tool-output")
        self.assertEqual(store.get_record(self.root, decision["id"])["status"], "active")

    def test_every_older_record_on_the_subject_is_superseded(self):
        a = store.write_record(self.root, store.new_record("decision", "Use npm", when="2026-12-01T10:00:00Z"))
        b = store.write_record(self.root, store.new_record("decision", "Use yarn", when="2026-12-02T10:00:00Z"))
        new, _ = store.add_record(self.root, store.new_record("decision", "Use pnpm"))
        self.assertEqual({store.get_record(self.root, r["id"])["status"] for r in (a, b)}, {"superseded"})
        self.assertIn("replaces", store.replaced_line(new))
        self.assertEqual([r["id"] for r in store.load_records(self.root, status="active")], [new["id"]])

    def test_remember_prints_what_replaced_what(self):
        old = self.decide("Use yarn for installs")
        proc = run_hook("remember.py", {}, self.root, stdin=json.dumps({"kind": "decision", "what": "Use pnpm for installs"}))
        line = [l for l in proc.stdout.splitlines() if "replaces" in l][0]
        self.assertRegex(line, r'^never-say-it-twice: dec-\S+ \("Use pnpm for installs"\) replaces %s \("Use yarn for '
                               r'installs"\), now superseded\.$' % old["id"])


class RelationTest(unittest.TestCase):
    def test_contradictions(self):
        for a, b in (("Use yarn to install dependencies.", "Use pnpm"), ("Run tests with jest", "Prefer vitest over jest"),
                     ("Never force-push to main", "Force-push to main is fine"), ("Indent with tabs", "Indent with 2 spaces"),
                     ("- Don't use default exports", "Use default exports")):
            self.assertEqual(tidy.relation(a, b), "contradiction", (a, b))

    def test_duplicates(self):
        for a, b in (("- Never commit directly to main.", "never commit directly to main"),
                     ("Use pnpm, not npm", "We use pnpm for everything"),
                     ("Run the linter before every commit", "Before every commit, run the linter")):
            self.assertEqual(tidy.relation(a, b), "duplicate", (a, b))

    def test_unrelated(self):
        for a, b in (("Don't use snapshot tests for components", "Snapshot tests are fine for API payloads"),
                     ("Never edit files in vendor", "Never edit generated migrations"),
                     ("Use TypeScript for new files", "Indent with 2 spaces"), ("Node 20 is required", "Use pnpm")):
            self.assertIsNone(tidy.relation(a, b), (a, b))

    def test_a_line_that_names_both_choices_agrees_with_the_one_it_picks(self):
        cases = (
            (("Don't use npm, we use pnpm.", "We use pnpm now"), "duplicate"),
            (("Never use npm, use pnpm", "Use pnpm, not npm"), "duplicate"),
            (("Don't use npm", "Use pnpm"), None),
            (("Use yarn", "Use pnpm"), "contradiction"),
            (("Never use npm, use pnpm", "Use npm"), "contradiction"),
            (("Don't use npm, we use pnpm", "Never use pnpm"), "contradiction"),
            # Every member in the forbidden part is rejected, not only the first: yarn is forbidden here.
            (("Don't use npm or yarn, use pnpm", "Use yarn"), "contradiction"),
        )
        for (a, b), want in cases:
            with self.subTest(a=a, b=b):
                self.assertEqual(tidy.relation(a, b), want)
                self.assertEqual(tidy.relation(b, a), want)

    def test_replacement(self):
        self.assertEqual(tidy.replacement("- Use yarn to install dependencies.", "Use pnpm, not npm"),
                         "- Use pnpm to install dependencies.")
        self.assertEqual(tidy.replacement("- Use yarn, not pnpm.", "Use pnpm"), "- Use pnpm, not yarn.")
        self.assertEqual(tidy.replacement("* Never force-push.", "Force-push to feature branches is fine"),
                         "* Force-push to feature branches is fine.")


class ForbiddenToolsTest(unittest.TestCase):
    """A never-statement rejects the tools it forbids when it starts with them, whatever follows."""

    def test_the_tools_a_never_statement_starts_with_are_rejected(self):
        cases = ((("Never use npm or yarn in this repo, use pnpm", "We use yarn"), "contradiction"),
                 (("Don't use npm or yarn here.", "Use yarn"), "contradiction"),
                 (("Never use npm or yarn for installs", "Package manager: yarn"), "contradiction"),
                 (("Never install packages with npm", "Use pnpm"), None),
                 (("Never run tests with jest", "Use vitest"), None),
                 (("Don't install dependencies with yarn", "Package manager: pnpm"), None))
        for (a, b), want in cases:
            with self.subTest(a=a, b=b):
                self.assertEqual(tidy.relation(a, b), want)
                self.assertEqual(tidy.relation(b, a), want)

    def test_foreign_joiners(self):
        pm = next(i for i, (group, _) in enumerate(store.ALTERNATIVES) if "npm" in group)
        self.assertEqual(tidy.choices("Nie npm oder yarn verwenden"), {pm: (set(), {"npm", "yarn"})})


class CommandsAreNotChoicesRelationTest(unittest.TestCase):
    """A line that only runs a command of a tool, or names it in a table, says nothing about choosing the tool."""

    NEVER_DB_PUSH = ("Never run pnpm db:push in this project; the shared database only changes through "
                     "migrations")

    # A project paragraph as CLAUDE.md files hold them: many topics, one of them running `pnpm check:links`.
    PARAGRAPH = (
        "This repository is the public atlas of noble houses, built with Next.js and deployed as a static site. "
        "Data loading starts in `lib/data/houses.ts`, which reads the source spreadsheets, hands every row to the "
        "parser in `lib/parser`, and turns names into stable slugs so that routes never change when a spelling is "
        "corrected. The family tree page uses a canvas engine in `components/tree/engine.ts`; the layout pass in "
        "`lib/tree/layout.ts` positions generations, spouses and siblings, and the renderer only paints what the "
        "viewport shows. Routes live under `app/`, one folder per house, with a generated sitemap and redirects "
        "for retired slugs. Translations are handled by our i18n module: every visible string sits in "
        "`messages/en.json` and `messages/de.json`, and the build fails when a key is missing in either locale. "
        "Heraldry images are optimised at build time and served from the CDN with long cache headers. Search "
        "uses a prebuilt index that is regenerated whenever the dataset changes, and the timeline view groups "
        "events by century with filters for wars, marriages and coronations. Accessibility matters: every "
        "interactive control needs a keyboard path and a visible focus ring, and colour is never the only cue. "
        "Before pushing a branch, run `pnpm check:links` to catch broken internal links between house pages, then "
        "make sure the preview deployment renders the tree without console warnings. Analytics are privacy "
        "friendly and collect no cookies. Content editors work in the spreadsheets, never in generated JSON, and "
        "the nightly job opens a pull request with their changes for review by a maintainer. Dark mode follows "
        "the system setting, print styles hide the navigation, and the map overlay draws borders per decade. "
        "Fonts are self-hosted, and the footer credits every archive we quote."
    )

    def test_a_command_or_a_table_row_does_not_contradict_a_never_rule_about_another_command(self):
        for line in ("1. `pnpm exec tsc --noEmit` passes (no TS errors), and",
                     "| Package manager | pnpm |",
                     "`pnpm test` runs Vitest (`tests/**`)."):
            with self.subTest(line):
                self.assertIsNone(tidy.relation(line, self.NEVER_DB_PUSH))
                self.assertIsNone(tidy.relation(self.NEVER_DB_PUSH, line))

    def test_a_short_line_is_no_duplicate_of_a_long_paragraph_that_mentions_it(self):
        self.assertGreaterEqual(len(self.PARAGRAPH), 1700)
        line = "Always run `pnpm check:links` before pushing."
        self.assertIsNone(tidy.relation(self.PARAGRAPH, line))
        self.assertIsNone(tidy.relation(line, self.PARAGRAPH))

    def test_a_table_row_is_no_duplicate_of_a_longer_line_on_the_same_code(self):
        row = "| Family tree | Canvas 2D engine (`components/tree/engine.ts`), one layout pass |"
        line = ("`lib/data/houses.ts` loads every house with its people (slugs from `lib/parser`), the canvas engine "
                "in `components/tree/engine.ts` draws it in one layout pass, and `lib/tree/layout.ts` positions the "
                "nodes")
        self.assertIsNone(tidy.relation(row, line))
        self.assertIsNone(tidy.relation(line, row))

    def test_duplicates_still_found(self):
        self.assertEqual(tidy.relation("Use pnpm.", "Use pnpm for installs and scripts."), "duplicate")
        self.assertEqual(tidy.relation("- Never commit directly to main.", "never commit directly to main"),
                         "duplicate")
        self.assertEqual(tidy.relation(self.NEVER_DB_PUSH, self.NEVER_DB_PUSH), "duplicate")

    def test_force_push_pair_is_pinned(self):
        # Pinned to what the code returned before the choice-words fix (None): it must not drift.
        self.assertIsNone(tidy.relation("Never force-push to main",
                                        "Force-pushing to main is fine on feature branches"))

    def test_choices_of_a_never_rule_about_a_command(self):
        self.assertEqual(tidy.choices("Never run `pnpm db:push` here."), {})

    def test_choices_reject_the_members_a_never_rule_forbids(self):
        pm = next(i for i, (group, _) in enumerate(store.ALTERNATIVES) if "pnpm" in group)
        self.assertEqual(tidy.choices("Never use npm or yarn"), {pm: (set(), {"npm", "yarn"})})
        self.assertEqual(tidy.choices("Nie npm verwenden"), {pm: (set(), {"npm"})})


class ForeignPolarityTest(unittest.TestCase):
    NEVER_RULES = ("Nikad ne pokreći git stash", "Никад не покрећи git stash", "Nemoj koristiti npm",
                   "Nie git stash ausführen", "Niemals git push --force", "Nunca ejecutes git stash", "No uses npm",
                   "Ne jamais lancer git stash", "N'utilise jamais npm")

    def test_negations_in_serbian_german_spanish_and_french(self):
        for what in self.NEVER_RULES:
            self.assertEqual(tidy.polarity(what), "-", what)

    def test_a_sentence_that_only_starts_with_ne_is_no_negation(self):
        self.assertEqual(tidy.polarity("Ne znam zašto build pada"), "+")

    def test_english_is_unchanged(self):
        for what in ("Never force-push to main", "Don't use npm", "npm is not allowed"):
            self.assertEqual(tidy.polarity(what), "-", what)
        for what in ("Use pnpm", "Nest components no deeper than three levels"):
            self.assertEqual(tidy.polarity(what), "+", what)


class TidyReportTest(TidyCase):
    def test_a_new_pnpm_decision_proposes_replacing_the_yarn_line(self):
        self.claude_md()
        rec = self.decide("Use pnpm, not npm", why="npm's lockfile breaks CI")
        out = self.report()
        self.assertIn("CLAUDE.md line 4 contradicts record %s" % rec["id"], out)
        self.assertIn("   old: - Use yarn to install dependencies.\n   new: - Use pnpm to install dependencies.", out)
        self.assertEqual(read(os.path.join(self.root, "CLAUDE.md")), CLAUDE_MD)  # proposed, never applied

    def test_a_line_that_picks_what_a_record_picks_is_no_contradiction(self):
        self.claude_md("# Project\n\n- Don't use npm, we use pnpm.\n")
        self.decide("We use pnpm now")
        found = tidy.findings(self.root, dead_pointers=False)
        self.assertEqual([f for f in found if f.kind == "contradiction"], [])

    def test_a_clean_file_has_nothing_to_tidy(self):
        self.claude_md()
        self.assertIn("Nothing to tidy", self.report())

    def test_duplicate_lines_and_records(self):
        self.claude_md(CLAUDE_MD + "- Never commit directly to main; open a pull request.\n")
        scoped = self.add("Indent with 2 spaces", kind="rule", paths=["src/**"])
        wide = self.add("Use TypeScript for all new files", kind="rule")
        out = self.report()
        self.assertIn("CLAUDE.md line 14 repeats line 5.\n   CLAUDE.md line 14\n"
                      "   old: - Never commit directly to main; open a pull request.\n   new: remove", out)
        self.assertIn("CLAUDE.md line 9 repeats record %s" % scoped["id"], out)
        # a project-wide record that CLAUDE.md states too is fine: it is just not printed twice
        self.assertNotIn(wide["id"], out)
        start = self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertIn("1 record is already in CLAUDE.md, so not repeated here (%s: line 8)." % wide["id"], start)
        self.assertNotIn("Use TypeScript for all new files\n", start)

    def test_records_that_contradict_each_other(self):
        a = store.write_record(self.root, store.new_record("rule", "Never force-push to main", when="2026-12-01T10:00:00Z"))
        b = store.write_record(self.root, store.new_record("rule", "Force-push to main is fine after review",
                                                           when="2026-12-02T10:00:00Z"))
        store.rebuild_index(self.root)
        self.assertIn("Contradicting records %s" % a["id"], self.report())
        self.assertIn("/never-say-it-twice:retire %s" % a["id"], self.report())
        self.assertIn(b["id"], self.report())

    def test_contradicting_lines_older_one_goes(self):
        git(self.root, "init", "-q", "-b", "main")
        commit(self.root, "CLAUDE.md", "# x\n\n- Never force-push to main.\n")
        import tests.test_conditions as tc
        tc.GIT_ENV["GIT_COMMITTER_DATE"] = "2030-01-01T00:00:00Z"
        try:
            commit(self.root, "CLAUDE.md", "# x\n\n- Never force-push to main.\n- Force-push to main is fine.\n")
        finally:
            del tc.GIT_ENV["GIT_COMMITTER_DATE"]
        out = self.report()
        self.assertIn("CLAUDE.md line 3 contradicts CLAUDE.md line 4; line 3 is the older one.", out)
        self.assertIn("   old: - Never force-push to main.\n   new: remove", out)

    def test_long_lines_and_long_files(self):
        long_line = "- " + "Keep handlers thin and move logic into services. " * 4 + "Name files after what they export."
        self.claude_md("# x\n\n" + long_line + "\n" + "".join("- note %d\n" % i for i in range(160)))
        out = self.report()
        self.assertIn("CLAUDE.md line 3 is %d characters (over 200): split it." % len(long_line), out)
        self.assertIn("   new: - Keep handlers thin and move logic into services.", out)
        self.assertIn("CLAUDE.md is 163 lines (over 150)", out)

    def test_a_long_line_is_split_at_sentence_ends_only_and_keeps_its_markup(self):
        line = ("- **Family tree:** the Jovanović branch was checked by Krsta G. Petrović and Radovan S. Marković "
                "in 2024. **Never** edit `wiki/families/*.md` by hand. Use the admin panel, it keeps every line byte "
                "for byte. Ask Krsta G. or Radovan S. before changing a name")
        self.assertGreater(len(line), 200)
        self.claude_md("# x\n\n" + line + "\n")
        out = self.report()
        self.assertIn("   old: %s\n"
                      "   new: - **Family tree:** the Jovanović branch was checked by Krsta G. Petrović and Radovan S. "
                      "Marković in 2024.\n"
                      "   new: - **Never** edit `wiki/families/*.md` by hand.\n"
                      "   new: - Use the admin panel, it keeps every line byte for byte.\n"
                      "   new: - Ask Krsta G. or Radovan S. before changing a name\n" % line, out)


    def test_dead_pointer_with_a_rename_from_git(self):
        git(self.root, "init", "-q", "-b", "main")
        commit(self.root, "Makefile", "test:\n\techo t\n")
        commit(self.root, "CLAUDE.md", "# x\n\nBefore pushing, run make test.\n")
        commit(self.root, "Makefile", "check:\n\techo t\n")
        out = self.report()
        self.assertIn("   old: Before pushing, run make test.\n   new: Before pushing, run make check.", out)
        git(self.root, "mv", "Makefile", "Makefile.keep")
        os.makedirs(os.path.join(self.root, "scripts"))
        commit(self.root, "scripts/deploy.sh")
        commit(self.root, "CLAUDE.md", "# x\n\nDeploy with `scripts/deploy.sh`.\n")
        git(self.root, "mv", "scripts", "bin")
        git(self.root, "commit", "-q", "-m", "move")
        self.assertIn("   old: Deploy with `scripts/deploy.sh`.\n   new: Deploy with `bin/deploy.sh`.", self.report())


class ProposeTest(TidyCase):
    def propose(self, line):
        proc = run_hook("tidy.py", {}, self.root, ["--propose"], stdin=line)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_a_contradicting_line_replaces_the_old_one(self):
        self.claude_md()
        out = self.propose("Use pnpm, not npm")
        self.assertIn("Replace the line it contradicts; do not add a second one:\n   CLAUDE.md line 4\n"
                      "   old: - Use yarn to install dependencies.\n   new: - Use pnpm to install dependencies.", out)

    def test_a_line_already_there_and_a_new_one(self):
        self.claude_md()
        self.assertIn("line 5 already says this", self.propose("never commit directly to main"))
        self.assertIn("add it as a new line after line 13:\n   new: - Rebase before merging.",
                      self.propose("- Rebase before merging."))


def _long_line(n):
    """A rule line over 200 characters whose words no other such line shares."""
    words = []
    for k in range(40):
        value, word = n * 100 + k, ""
        for _ in range(4):
            value, digit = divmod(value, 26)
            word += "abcdefghijklmnopqrstuvwxyz"[digit]
        words.append("q" + word)
    return "- " + " ".join(words) + "."


QUIET = ("Mention these in one short line each only if the person's prompt is about CLAUDE.md or the project memory; "
         "otherwise do what was asked and say nothing about them.")


class SessionStartTidyTest(TidyCase):
    def start(self):
        return self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})

    def tidy_lines(self, out):
        return [l for l in out.splitlines() if l.startswith("- Tidy:")]

    def test_a_contradiction_carries_the_line_it_would_become(self):
        # Without it, Claude words the replacement itself and drifts ("Use pnpm (not yarn) to install packages").
        self.claude_md("# Shop\n\n- Use yarn to install packages.\n- Run the tests with `node test.js`.\n")
        rec = self.decide("Use pnpm, not yarn", why="yarn kept breaking the workspace links")
        out = self.start()
        [line] = self.tidy_lines(out)
        self.assertTrue(line.startswith('- Tidy: CLAUDE.md line 3 contradicts record %s "Use pnpm, not yarn" (person, '
                                        % rec["id"]), line)
        self.assertRegex(line, r'\(person, \d{4}-\d\d-\d\d\) → "- Use pnpm to install packages\."$')
        self.assertNotIn("Propose", out)
        self.assertIn(QUIET, out)

    def test_a_duplicate_carries_no_replacement(self):
        self.claude_md("# x\n\n- Never commit directly to main.\n- Keep functions short.\n"
                       "- Never commit directly to main.\n")
        [line] = self.tidy_lines(self.start())
        self.assertEqual(line, "- Tidy: CLAUDE.md line 5 repeats line 3.")

    def test_runs_when_the_store_changed_and_prints_findings_only(self):
        self.claude_md()
        self.assertNotIn("Tidy:", self.start())
        rec = self.decide("Use pnpm, not npm")
        out = self.start()
        self.assertIn('- Tidy: CLAUDE.md line 4 contradicts record %s "Use pnpm, not npm" (person, ' % rec["id"], out)
        self.assertNotIn("Propose:", out)  # the proposal stays in /never-say-it-twice:tidy
        self.assertIn(QUIET, out)
        self.assertNotIn("Tidy:", self.start())  # nothing changed since

    def test_long_lines_are_one_line_and_never_a_list(self):
        self.claude_md("# x\n\n- Never commit directly to main.\n"
                       + "".join(_long_line(n) + "\n" for n in range(30))
                       + "- Never commit directly to main.\n")
        out = self.start()
        lines = self.tidy_lines(out)
        self.assertEqual(lines, [
            "- Tidy: CLAUDE.md line 34 repeats line 3.",
            "- Tidy: CLAUDE.md has 30 lines over 200 characters; run /never-say-it-twice:tidy to see them."], out)
        self.assertEqual(len([l for l in out.splitlines() if "lines over 200 characters" in l]), 1)
        self.assertNotIn("Propose:", out)
        self.assertIn(QUIET, out)
        self.assertNotIn("tell the person about these in your first reply", out)
        # The full list stays in tidy.
        report = self.report()
        self.assertEqual(report.count("characters (over 200)"), 30)
        self.assertIn("CLAUDE.md line 34 repeats line 3.", report)

    def test_a_long_file_joins_the_long_lines_on_their_one_line(self):
        short = ["- " + " ".join(_long_line(n)[2:].split()[:3]) + "." for n in range(1, 170)]
        self.claude_md("# x\n\n" + _long_line(0) + "\n" + "".join(line + "\n" for line in short))
        self.assertEqual(self.tidy_lines(self.start()), [
            "- Tidy: CLAUDE.md has 1 line over 200 characters and is 172 lines long (over 150); run "
            "/never-say-it-twice:tidy to see them."])

    def test_at_most_three_lines_about_what_to_fix(self):
        self.claude_md("# x\n\n" + "".join("- Never commit file%d.txt to the repo, ever, please.\n" % (i % 2)
                                           for i in range(30)))
        lines = self.tidy_lines(self.start())
        self.assertEqual(len(lines), 4)
        self.assertRegex(lines[-1], r"^- Tidy: \d+ more; run /never-say-it-twice:tidy for all of them\.$")

    def test_nothing_to_tidy_prints_no_tidy_line(self):
        self.claude_md("# x\n\n- Use pnpm.\n- Indent with 2 spaces.\n")
        self.decide("Prices are integer cents")
        out = self.start()
        self.assertNotIn("Tidy", out)
        self.assertNotIn(QUIET, out)


class ClaudeMdGuardTest(TidyCase):
    def test_appending_a_contradicting_line_is_refused_with_the_old_line_quoted(self):
        path = self.claude_md()
        out = self.pre("Edit", {"file_path": path, "old_string": "- Indent with 2 spaces.\n",
                                "new_string": "- Indent with 2 spaces.\n- Use pnpm to install dependencies.\n"})
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn('line 4 says otherwise and would stay: "- Use yarn to install dependencies."',
                      out["permissionDecisionReason"])
        self.assertIn('edit it from "- Use yarn to install dependencies." to "- Use pnpm to install dependencies."',
                      out["permissionDecisionReason"])

    def test_replacing_the_line_is_fine(self):
        path = self.claude_md()
        self.assertEqual(self.pre("Edit", {"file_path": path, "old_string": "- Use yarn to install dependencies.",
                                           "new_string": "- Use pnpm to install dependencies."}), {})
        self.assertEqual(self.pre("Write", {"file_path": path, "content": CLAUDE_MD.replace("yarn", "pnpm")}), {})

    def test_a_repeated_line_is_refused(self):
        path = self.claude_md()
        out = self.pre("Edit", {"file_path": path, "old_string": "## Testing\n",
                                "new_string": "## Testing\n- Never commit directly to main.\n"})
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("line 5 already says this", out["permissionDecisionReason"])

    def test_a_line_that_contradicts_an_active_record_is_refused(self):
        path = self.claude_md(CLAUDE_MD.replace("- Use yarn to install dependencies.\n", ""))
        rec = self.decide("We use bun to install, not pnpm", who="person")
        add = lambda line: self.pre("Edit", {"file_path": path, "old_string": "- Indent with 2 spaces.\n",
                                             "new_string": "- Indent with 2 spaces.\n%s\n" % line})
        out = add("- Install with pnpm, not bun.")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertEqual(out["permissionDecisionReason"], (
            'never-say-it-twice: this adds "- Install with pnpm, not bun." to CLAUDE.md, but the project memory says '
            'otherwise: %s "We use bun to install, not pnpm" (person, %s). Change the record with '
            "/never-say-it-twice:remember or leave the line out." % (rec["id"], rec["source"]["when"][:10])))
        self.assertEqual(add("- Install with bun."), {})  # says what the memory says: fine

    def test_only_project_wide_rules_decisions_and_preferences_refuse_a_line(self):
        path = self.claude_md(CLAUDE_MD.replace("- Use yarn to install dependencies.\n", ""))
        self.decide("We use bun to install, not pnpm", paths=["tools/**"])
        self.decide("We use bun to install, not pnpm", kind="failure", tools=["Bash:pnpm install*"])
        retired = self.decide("Install with bun, never pnpm", kind="rule")
        store.update_field(self.root, retired["id"], "status", "retired")
        self.assertEqual(self.pre("Edit", {"file_path": path, "old_string": "- Indent with 2 spaces.\n",
                                           "new_string": "- Indent with 2 spaces.\n- Install with pnpm.\n"}), {})

    def test_other_files_are_not_guarded(self):
        self.claude_md()
        path = self.claude_md("- Use yarn\n", rel="docs/notes.md")
        self.assertEqual(self.pre("Edit", {"file_path": path, "old_string": "- Use yarn\n",
                                           "new_string": "- Use yarn\n- Use pnpm\n"}), {})

    def test_tidy_runs_without_a_prompt(self):
        script = os.path.join(hooklib.plugin_root() if os.environ.get("CLAUDE_PLUGIN_ROOT") else
                              os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "tidy.py")
        ok = ['python3 "%s"' % script, 'python3 "%s" --propose <<\'LINE\'\n- Use pnpm\nLINE' % script]
        bad = ['python3 "%s"; rm -rf x' % script, 'python3 "%s" --propose <<\'LINE\'\nLINE\nrm x\nLINE' % script]
        for command in ok:
            self.assertEqual(self.pre("Bash", {"command": command}).get("permissionDecision"), "allow", command)
        for command in bad:
            self.assertNotEqual(self.pre("Bash", {"command": command}).get("permissionDecision"), "allow", command)


class PromptInstructionTest(TidyCase):
    def test_only_when_the_prompt_is_about_claude_md(self):
        say = lambda prompt: self.hook("prompt_submit.py", {"prompt": prompt})
        self.assertIn("--propose", say("make that permanent in CLAUDE.md"))
        self.assertIn("never add a second line that says otherwise", say("add it to the project instructions for good"))
        self.assertNotIn("--propose", say("run the tests"))


class SplitLineTest(unittest.TestCase):
    def assert_kept(self, line, parts):
        prefix = tidy._PREFIX.match(line)
        prefix = prefix.group(1) if prefix else ""
        for part in parts:
            self.assertTrue(part.startswith(prefix), part)
        self.assertEqual(" ".join(p[len(prefix):] for p in parts).split(), line[len(prefix):].split())

    def test_every_split_keeps_the_text_exactly(self):
        for line in (
            "- Keep `__init__.py` files empty. Put **all** logic in modules, e.g. Services. Run `make test` first!",
            "1. Ask Dr. Smith or Prof. Jones. Then ask Mr. Brown, etc. Never skip it.",
            "Napomena: npr. Petar P. Petrović zna. Pitaj njega. Шта даље? Ништа.",
            "* Use the U.S. region. Talk to J. R. R. Tolkien first. ¿Por qué? Porque sí.",
            "Edit config.py. Then restart",
        ):
            with self.subTest(line):
                self.assert_kept(line, tidy.split_line(line))

    def test_where_it_splits(self):
        cases = {
            "- Keep `__init__.py` files empty. Put **all** logic in modules.":
                ["- Keep `__init__.py` files empty.", "- Put **all** logic in modules."],
            "Ask Dr. Smith, e.g. Monday. Then ask Krsta G. Petrović. Done":
                ["Ask Dr. Smith, e.g. Monday.", "Then ask Krsta G. Petrović.", "Done"],
            "Pitaj npr. Marka. Шта даље? Ништа.": ["Pitaj npr. Marka.", "Шта даље?", "Ништа."],
            "- **Never do this. Always do that.** Then Z.": ["- **Never do this. Always do that.**", "- Then Z."],
            "Run `make a. Then b` now. Next": ["Run `make a. Then b` now.", "Next"],
            "One sentence, no end": ["One sentence, no end"],
        }
        for line, parts in cases.items():
            with self.subTest(line):
                self.assertEqual(tidy.split_line(line), parts)


STACK_MD = """# Acme web

## Stack
| Area | Choice |
|------|--------|
| Package manager | pnpm |
| Tests | vitest |

- Never commit directly to main; open a pull request.
"""


class TableRowTest(TidyCase):
    """A CLAUDE.md that states its choices in a table: each data row is a statement like a prose line."""

    def test_rows_are_rule_lines_but_header_and_separator_are_not(self):
        lines = tidy.rule_lines("CLAUDE.md", STACK_MD.splitlines())
        self.assertEqual([(l.number, l.body) for l in lines],
                         [(6, "Package manager: pnpm"), (7, "Tests: vitest"),
                          (9, "Never commit directly to main; open a pull request")])

    def test_a_row_that_contradicts_a_record_is_proposed_for_replacement_as_a_row(self):
        self.claude_md(STACK_MD)
        rec = self.decide("We use bun")
        out = self.report()
        self.assertIn("CLAUDE.md line 6 contradicts record %s" % rec["id"], out)
        self.assertIn("   old: | Package manager | pnpm |\n   new: | Package manager | bun |", out)

    def test_a_row_that_cannot_be_swapped_word_for_word_gets_no_prose_in_its_place(self):
        self.claude_md(STACK_MD)
        rec = self.decide("Use bun, never pnpm or npm, for every package")
        out = self.report()
        self.assertIn("CLAUDE.md line 6 contradicts record %s" % rec["id"], out)
        self.assertNotIn("new: - ", out)
        self.assertNotIn("new: Use bun", out)

    def test_appending_a_contradicting_row_is_refused(self):
        path = self.claude_md(STACK_MD)
        out = self.pre("Edit", {"file_path": path, "old_string": "| Tests | vitest |\n",
                                "new_string": "| Tests | vitest |\n| Package manager | bun |\n"})
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn('line 6 says otherwise and would stay: "| Package manager | pnpm |"',
                      out["permissionDecisionReason"])
        self.assertIn('edit it from "| Package manager | pnpm |" to "| Package manager | bun |"',
                      out["permissionDecisionReason"])

    def test_appending_a_contradicting_prose_line_is_refused_with_the_row_to_change(self):
        path = self.claude_md(STACK_MD)
        out = self.pre("Edit", {"file_path": path, "old_string": "- Never commit",
                                "new_string": "- Use bun to install dependencies.\n- Never commit"})
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn('edit it from "| Package manager | pnpm |" to "| Package manager | bun |"',
                      out["permissionDecisionReason"])

    def test_changing_the_row_is_fine(self):
        path = self.claude_md(STACK_MD)
        self.assertEqual(self.pre("Edit", {"file_path": path, "old_string": "| Package manager | pnpm |",
                                           "new_string": "| Package manager | bun |"}), {})

    def test_propose_replaces_the_row(self):
        self.claude_md(STACK_MD)
        proc = run_hook("tidy.py", {}, self.root, ["--propose"], stdin="- Use bun to install dependencies.")
        self.assertIn("   old: | Package manager | pnpm |\n   new: | Package manager | bun |", proc.stdout)

    def test_rows_of_one_table_are_compared_only_when_their_first_cell_is_the_same(self):
        tools = "# x\n\n| Tool | Status |\n|---|---|\n| npm | dropped in 2025 |\n| pnpm | in use |\n"
        path = self.claude_md(tools)
        self.assertNotIn("contradicts", self.report())
        self.assertEqual(self.pre("Edit", {"file_path": path, "old_string": "| pnpm | in use |\n",
                                           "new_string": "| pnpm | in use |\n| bun | on trial |\n"}), {})
        self.claude_md(STACK_MD.replace("| Tests | vitest |", "| Package manager | bun |"))
        self.assertIn("CLAUDE.md line 6 contradicts CLAUDE.md line 7", self.report())


class ImperativePolarityTest(unittest.TestCase):
    """A negated imperative forbids: "Не дирај ...", "Ne diraj ...", "Fass ... nicht an", "No toques ...",
    "Ne touche pas ..."; "Не знам" (I don't know) does not."""

    def test_negated_imperatives_forbid(self):
        for what in ("Не дирај wiki/families/", "Ne diraj wiki/families", "Не мењај ништа у wiki/families/",
                     "Не бриши старе миграције", "Не пиши у dist/", "Не додај зависности", "Не комитуј .env",
                     "Ne komituj .env", "Ne dodaj zavisnosti", "Fass wiki/families nicht an", "Ändere dist/ nicht",
                     "Führe nie pnpm db:push lokal aus", "No toques wiki/families", "No borres las migraciones",
                     "Ne touche pas à wiki/families", "Ne modifie jamais dist/"):
            with self.subTest(what=what):
                self.assertEqual(tidy.polarity(what), "-")

    def test_statements_after_ne_do_not(self):
        for what in ("Не знам зашто билд пада", "Ne znam zašto build pada", "Не могу да нађем фајл",
                     "Ne mogu da nađem fajl", "Не треба нам то", "Ne treba nam to", "Не желим да чекам",
                     "Ne želim da čekam", "Ne vidim grešku", "Не видим грешку", "Fass dich kurz"):
            with self.subTest(what=what):
                self.assertEqual(tidy.polarity(what), "+")


if __name__ == "__main__":
    unittest.main()
