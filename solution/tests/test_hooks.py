"""The hook scripts, run the way Claude Code runs them: a subprocess with the hook JSON on stdin."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(PLUGIN, "scripts")
sys.path.insert(0, SCRIPTS)

import decisions  # noqa: E402
import hooklib  # noqa: E402
import pre_tool_use  # noqa: E402
import store  # noqa: E402
from tests.secrets import SECRETS  # noqa: E402

SESSION = "11111111-2222-3333-4444-555555555555"
SERBIAN = ("Od sada fajlove u wiki/families ne menjamo rukom, samo kroz admin panel, jer admin čuva svaku liniju "
           "bajt za bajt.")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def run_hook(script, hook_input, root, args=(), stdin=None):
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=PLUGIN, CLAUDE_PROJECT_DIR=root)
    proc = subprocess.run([sys.executable, os.path.join(SCRIPTS, script)] + list(args),
                          input=json.dumps(hook_input) if stdin is None else stdin, capture_output=True, text=True,
                          env=env, cwd=root, timeout=30)
    return proc


def user(text, ts="2026-12-07T10:00:00.000Z", **extra):
    entry = {"type": "user", "message": {"role": "user", "content": text}, "timestamp": ts}
    entry.update(extra)
    return entry


def assistant_writes(path, ts="2026-12-07T10:00:05.000Z"):
    return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": [
        {"type": "tool_use", "name": "Write", "id": "t1", "input": {"file_path": path, "content": "..."}}]}}


class HookCase(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-hooks-"))

    def tearDown(self):
        shutil.rmtree(self.root)

    def hook(self, script, hook_input=None, args=()):
        data = {"session_id": SESSION, "cwd": self.root}
        data.update(hook_input or {})
        proc = run_hook(script, data, self.root, args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stdout

    def transcript(self, entries):
        path = os.path.join(self.root, "transcript.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e) + "\n")
        return path

    def add(self, what, **kw):
        kw.setdefault("who", "person")
        return store.add_record(self.root, store.new_record(kw.pop("kind", "decision"), what, **kw))[0]


class SessionStartTest(HookCase):
    def test_creates_the_store_and_says_so(self):
        out = self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertTrue(os.path.isfile(os.path.join(store.memory_dir(self.root), "index.md")))
        self.assertIn(".claude/memory/", out)
        self.assertIn("No project-wide records yet", out)

    def test_prints_project_wide_records_in_full_and_nothing_of_scoped_ones(self):
        wide = self.add("Use pnpm, not npm", why="npm's lockfile breaks CI",
                        said="we decided to use pnpm, npm's lockfile breaks CI")
        scoped = [self.add("API payloads use snake_case", why="the mobile app expects it", paths=["src/api/**"]),
                  self.add("Deploys go through the release script", kind="rule", tasks=["deploy"]),
                  self.add("Run psql only against the replica", kind="rule", tools=["Bash:psql*"])]
        out = self.hook("session_start.py")
        self.assertIn(wide["id"], out)
        self.assertIn("why: npm's lockfile breaks CI", out)
        self.assertIn('said: "we decided to use pnpm, npm\'s lockfile breaks CI"', out)
        for rec in scoped:
            self.assertNotIn(rec["id"], out)
            self.assertNotIn(rec["what"], out)
        self.assertIn("3 more records apply only to certain folders, tasks or commands", out)

    def test_stays_short(self):
        words = ("alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa "
                 "quebec romeo sierra tango uniform victor whiskey xray yankee zulu amber cobalt indigo jade").split()
        for n, word in enumerate(words):
            self.add("Prefer %sware over %stool for %sjobs" % (word, word, word), why="reason %d" % n)
        out = self.hook("session_start.py")
        self.assertLessEqual(len(out.splitlines()), 62)
        self.assertIn("more", out)

    def test_retired_records_are_left_out(self):
        rec = self.add("Deploy from the old server")
        store.retire(self.root, rec["id"], "server is gone")
        self.assertNotIn(rec["id"], self.hook("session_start.py"))

    def test_a_never_rule_is_shown_whatever_its_scope_with_where_it_is_enforced(self):
        push = self.add("Never force-push to main in this repo", why="others build on main",
                        tools=["Bash:git push --force*"])
        dist = self.add("Never edit files in dist by hand", kind="rule", why="the build overwrites them",
                        paths=["dist/**"])
        wide = self.add("Prices are integer cents", why="floats broke the invoice totals")
        scoped = self.add("Run psql only against the replica", kind="rule", tools=["Bash:psql*"])
        out = self.hook("session_start.py")
        block = out.split("Project-wide records")[1]
        for rec in (push, dist, wide):
            self.assertIn(rec["id"], block)
        self.assertNotIn(scoped["id"], out)
        self.assertIn("  enforced on: Bash `git push --force*`", block)
        self.assertIn("  enforced on: dist/**", block)
        # never-rules first, then the rest, then the count, which leaves the never-rules out
        self.assertLess(block.index(push["id"]), block.index(wide["id"]))
        self.assertLess(block.index(dist["id"]), block.index(wide["id"]))
        self.assertIn("1 more record applies only to certain folders, tasks or commands", block)
        self.assertLess(block.index(wide["id"]), block.index("1 more record applies"))

    def test_dead_pointers_and_duplicates_share_three_short_lines(self):
        for rel, text in (("Makefile", "build:\n\techo hi\n.PHONY: build\n"),
                          ("CLAUDE.md", "# Project\n\n- Use pnpm for installs.\n- Keep functions short.\n"
                                        "- Always run make test before pushing.\n- Run make lint after every edit.\n"
                                        "- Use pnpm for installs.\n- Keep functions short.\n")):
            with open(os.path.join(self.root, rel), "w", encoding="utf-8") as f:
                f.write(text)
        out = self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        lines = [l for l in out.splitlines() if l.startswith(("- Tidy:", "- Possibly stale: CLAUDE.md"))]
        self.assertEqual(len(lines), 4, out)
        self.assertEqual(lines[-1], "- Tidy: 1 more; run /never-say-it-twice:tidy for all of them.")
        self.assertEqual(len([l for l in lines if "repeats line" in l]) + len(
            [l for l in lines if l.startswith("- Possibly stale: CLAUDE.md")]), 3)
        self.assertTrue(any(l.startswith("- Possibly stale: CLAUDE.md line 5") for l in lines), lines)
        self.assertNotIn("Propose", out)
        report = self.hook("tidy.py")  # the edits stay in tidy
        self.assertIn("CLAUDE.md line 7 repeats line 3.", report)
        self.assertIn("CLAUDE.md line 8 repeats line 4.", report)
        self.assertIn("CLAUDE.md line 5 points at what is gone", report)
        self.assertIn("CLAUDE.md line 6 points at what is gone", report)

    def test_a_never_rule_without_a_command_says_so_in_one_short_line(self):
        rec = self.add("Never deploy on Fridays", kind="rule", why="nobody is around on the weekend")
        out = self.hook("session_start.py")
        self.assertIn(rec["id"], out)
        self.assertIn("  enforced on: nothing the plugin can match", out)
        self.assertNotIn("more record", out)

    def test_never_rules_come_first_and_it_still_stays_short(self):
        words = ("alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa "
                 "quebec romeo sierra tango uniform victor whiskey xray yankee zulu").split()
        for n, word in enumerate(words):
            self.add("Prefer %sware over %stool for %sjobs" % (word, word, word), why="reason %d" % n)
        push = self.add("Never force-push to main", tools=["Bash:git push --force*"], why="others build on main")
        out = self.hook("session_start.py")
        self.assertLessEqual(len(out.splitlines()), 62)
        self.assertIn(push["id"], out)
        self.assertIn("more in .claude/memory/index.md", out)


NPM_LINE = "- Never run `npm install`"
GENERATED_LINE = "- Don't edit anything in `src/generated/`"


class WrittenCase(HookCase):
    """A CLAUDE.md with a never-line about a command and one about a path, and the files the path one names."""

    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", "# Project\n\n%s\n%s\n- Keep functions short.\n" % (NPM_LINE, GENERATED_LINE))
        self.write("src/generated/a.ts", "export {}\n")
        self.write("src/main.ts", "export {}\n")

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def start(self):
        return self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})

    def call(self, script, event, tool, tool_input):
        proc = run_hook(script, {"session_id": SESSION, "cwd": self.root, "hook_event_name": event,
                                 "tool_name": tool, "tool_input": tool_input, "tool_response": {}}, self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"] if proc.stdout.strip() else {}

    def imported(self, status="active"):
        """{the line as written: record} for the records imported from what the person wrote."""
        return {r["source"]["said"]: r for r in store.load_records(self.root, status=status)
                if r["source"]["said"] in (NPM_LINE, GENERATED_LINE, "- Never run `git stash`")}


class WrittenNeverRulesTest(WrittenCase):
    """A never-rule the person wrote by hand in CLAUDE.md is enforced like a record: session start imports it."""

    def test_session_start_imports_each_never_line_as_a_rule_record(self):
        import enforce
        out = self.start()
        records = self.imported()
        self.assertEqual(sorted(records), sorted([NPM_LINE, GENERATED_LINE]))
        npm, generated = records[NPM_LINE], records[GENERATED_LINE]
        for rec, number in ((npm, 3), (generated, 4)):
            self.assertEqual((rec["kind"], rec["source"]["who"], rec["enforce"], rec["breaches"]),
                             ("rule", "person", "remind", 0))
            self.assertIn("CLAUDE.md line %d" % number, rec["why"])
            self.assertEqual(rec["applies"], {"paths": [], "tasks": [], "tools": []})
        self.assertEqual(enforce.implied_commands(npm), ["npm install"])
        self.assertEqual(enforce.implied_paths(generated, self.root), ["src/generated/**"])
        self.assertEqual(len(store.load_records(self.root, status="active")), 2)  # "Keep functions short" forbids nothing
        # CLAUDE.md already says them: not printed a second time.
        self.assertNotIn("Project-wide records", out)
        self.assertNotIn("Never run `npm install`", out.split("Since the last session")[0])

    def test_a_committed_line_keeps_the_time_git_blame_gives_it(self):
        env = dict(os.environ, GIT_AUTHOR_DATE="2025-03-04T05:06:07Z", GIT_COMMITTER_DATE="2025-03-04T05:06:07Z",
                   GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
                   GIT_COMMITTER_EMAIL="t@example.invalid")
        for args in (["init", "-q"], ["add", "CLAUDE.md"], ["commit", "-q", "-m", "rules"]):
            subprocess.run(["git"] + args, cwd=self.root, env=env, check=True, capture_output=True)
        self.start()
        self.assertEqual(self.imported()[NPM_LINE]["source"]["when"], "2025-03-04T05:06:07Z")

    def test_breaking_it_twice_blocks_and_the_denial_quotes_the_line(self):
        self.start()
        npm = {"command": "npm install"}
        self.assertNotEqual(self.call("pre_tool_use.py", "PreToolUse", "Bash", npm).get("permissionDecision"), "deny")
        self.assertIn("Breach 1 of 2", self.call("post_tool_use.py", "PostToolUse", "Bash", npm)["additionalContext"])
        self.assertNotEqual(self.call("pre_tool_use.py", "PreToolUse", "Bash", npm).get("permissionDecision"), "deny")
        self.call("post_tool_use.py", "PostToolUse", "Bash", npm)
        rec = self.imported()[NPM_LINE]
        self.assertEqual((rec["breaches"], rec["enforce"]), (2, "block"))
        denied = self.call("pre_tool_use.py", "PreToolUse", "Bash", npm)
        self.assertEqual(denied["permissionDecision"], "deny")
        self.assertIn("CLAUDE.md line 3", denied["permissionDecisionReason"])
        self.assertIn(NPM_LINE, denied["permissionDecisionReason"])
        # Another command is not this rule.
        self.assertNotEqual(self.call("pre_tool_use.py", "PreToolUse", "Bash", {"command": "npm test"})
                            .get("permissionDecision"), "deny")

    def test_an_edit_in_the_named_folder_is_a_breach(self):
        self.start()
        edit = {"file_path": os.path.join(self.root, "src", "generated", "a.ts"), "old_string": "{}",
                "new_string": "{ }"}
        note = self.call("post_tool_use.py", "PostToolUse", "Edit", edit)["additionalContext"]
        self.assertIn("Breach 1 of 2", note)
        self.assertEqual(self.imported()[GENERATED_LINE]["breaches"], 1)
        elsewhere = dict(edit, file_path=os.path.join(self.root, "src", "main.ts"))
        self.assertEqual(self.call("post_tool_use.py", "PostToolUse", "Edit", elsewhere), {})
        self.assertEqual(self.imported()[GENERATED_LINE]["breaches"], 1)

    def test_a_second_session_start_imports_nothing_new(self):
        self.start()
        first = sorted(r["id"] for r in store.load_records(self.root))
        self.assertEqual(len(first), 2)
        log = read(os.path.join(store.memory_dir(self.root), "log.md"))
        self.start()
        self.assertEqual(sorted(r["id"] for r in store.load_records(self.root)), first)
        self.assertEqual(read(os.path.join(store.memory_dir(self.root), "log.md")), log)

    def test_a_changed_or_removed_line_retires_its_record(self):
        self.start()
        ids = {said: rec["id"] for said, rec in self.imported().items()}
        self.write("CLAUDE.md", "# Project\n\n- Never run `npm install` without --frozen-lockfile... rewritten\n"
                                "- Keep functions short.\n")
        self.start()
        retired = self.imported(status="retired")
        self.assertEqual(sorted(r["id"] for r in retired.values()), sorted(ids.values()))
        log = read(os.path.join(store.memory_dir(self.root), "log.md"))
        self.assertIn("retired %s: CLAUDE.md line 3 was changed or removed" % ids[NPM_LINE], log)

    def test_a_line_put_back_is_enforced_again(self):
        self.start()
        first = self.imported()[NPM_LINE]["id"]
        self.write("CLAUDE.md", "# Project\n\n%s\n- Keep functions short.\n" % GENERATED_LINE)
        self.start()
        self.assertEqual(store.get_record(self.root, first)["status"], "retired")
        self.write("CLAUDE.md", "# Project\n\n%s\n%s\n- Keep functions short.\n" % (NPM_LINE, GENERATED_LINE))
        out = self.start()
        again = self.imported()[NPM_LINE]
        self.assertNotEqual(again["id"], first)
        self.assertTrue(again["id"].startswith(first))
        self.assertEqual((again["status"], again["enforce"], again["breaches"]), ("active", "remind", 0))
        self.assertEqual(store.get_record(self.root, first)["status"], "retired")
        self.assertIn('Now enforced: CLAUDE.md line 3 "Never run `npm install`"', out)
        log = read(os.path.join(store.memory_dir(self.root), "log.md"))
        self.assertIn("re-imported %s" % again["id"], log)
        self.assertIn("(CLAUDE.md line 3)", log.split("re-imported")[1].splitlines()[0])
        npm = {"command": "npm install"}
        self.assertIn("Breach 1 of 2", self.call("post_tool_use.py", "PostToolUse", "Bash", npm)["additionalContext"])
        self.call("post_tool_use.py", "PostToolUse", "Bash", npm)
        self.assertEqual(self.call("pre_tool_use.py", "PreToolUse", "Bash", npm)["permissionDecision"], "deny")
        # A fourth start imports nothing more; removed and put back again, it comes back once more.
        self.start()
        self.assertEqual(len([r for r in store.load_records(self.root) if r["id"].startswith(first)]), 2)
        self.write("CLAUDE.md", "# Project\n\n%s\n- Keep functions short.\n" % GENERATED_LINE)
        self.start()
        self.write("CLAUDE.md", "# Project\n\n%s\n%s\n- Keep functions short.\n" % (NPM_LINE, GENERATED_LINE))
        self.assertIn("Now enforced", self.start())
        mine = [r for r in store.load_records(self.root) if r["id"].startswith(first)]
        self.assertEqual(sorted(r["status"] for r in mine), ["active", "retired", "retired"])

    def test_a_line_whose_record_was_ended_another_way_stays_skipped(self):
        self.start()
        rec = self.imported()[NPM_LINE]
        mine = self.add("Running `npm install` is fine again", kind="decision")
        store.update_field(self.root, rec["id"], "status", "superseded")
        store.update_field(self.root, rec["id"], "superseded_by", mine["id"])
        self.write("CLAUDE.md", "# Project\n\n%s\n- Keep functions short.\n" % GENERATED_LINE)
        self.start()
        self.write("CLAUDE.md", "# Project\n\n%s\n%s\n- Keep functions short.\n" % (NPM_LINE, GENERATED_LINE))
        out = self.start()
        self.assertNotIn(NPM_LINE, self.imported())
        self.assertNotIn("Now enforced", out)
        # Retired by the person (not because the line went): put back, it stays skipped too.
        self.write("CLAUDE.md", "# Project\n\n- Never run `git stash`\n")
        self.start()
        stash = self.imported()["- Never run `git stash`"]
        store.retire(self.root, stash["id"], "the person retired it")
        self.write("CLAUDE.md", "# Project\n\n- Keep functions short.\n")
        self.start()
        self.write("CLAUDE.md", "# Project\n\n- Never run `git stash`\n")
        self.assertNotIn("Now enforced", self.start())
        self.assertNotIn("- Never run `git stash`", self.imported())

    def test_a_record_that_already_says_it_imports_nothing(self):
        mine = self.add("Never run `npm install`", kind="rule", why="the lockfile is pnpm's")
        self.start()
        self.assertEqual(sorted(self.imported()), [GENERATED_LINE])
        self.assertEqual(store.get_record(self.root, mine["id"])["status"], "active")

    def test_a_line_in_a_rules_file_is_imported_but_not_one_scoped_to_paths(self):
        self.write(".claude/rules/tooling.md", "# Tooling\n\n- Never run `git stash`\n")
        self.write(".claude/rules/web.md", '---\npaths:\n  - "web/**"\n---\n\n- Never run `yarn build`\n')
        self.start()
        records = self.imported()
        self.assertIn("- Never run `git stash`", records)
        self.assertIn(".claude/rules/tooling.md line 3", records["- Never run `git stash`"]["why"])
        self.assertFalse(any("yarn" in r["what"] for r in store.load_records(self.root)))


QUALIFIED = ("Never run `git push` without asking me", "Never run `npm test` without building first",
             "Don't run `rm -rf` outside tmp/", "Never run `python manage.py migrate` on prod",
             "- Never run `pnpm db:export` in CI", "Never edit `src/generated/` unless the schema changed",
             "Only run `make deploy` from CI")
BLANKET = ("Never run `npm install`.", "Don't edit anything in `src/generated/`", "Never force-push to main",
           "Never run `git stash` in this repo")


class QualifiedNeverLineTest(WrittenCase):
    """A never-line with a qualifier after the command or path holds only sometimes: it is not enforced."""

    def candidates(self, *lines):
        import written
        self.write("CLAUDE.md", "# Project\n\n" + "\n".join(lines) + "\n")
        self.write("tmp/.keep", "")
        return [line.text for line in written.candidates(self.root)]

    def test_a_line_with_a_qualifier_is_not_a_candidate(self):
        for line in QUALIFIED:
            with self.subTest(line=line):
                self.assertEqual(self.candidates(line), [])

    def test_a_blanket_line_is_still_a_candidate(self):
        # "in this repo" and "to main" are no qualifiers (enforce._FILLER_END, a branch).
        for line in BLANKET:
            with self.subTest(line=line):
                self.assertEqual(self.candidates(line), [line])

    def test_qualifiers_in_other_languages(self):
        for line in ("Nikad ne pokreći `git stash` bez pitanja", "Nie `git stash` ausführen ohne Rückfrage",
                     "Nunca ejecutes `git stash` sin preguntar", "N'exécute jamais `git stash` sans demander",
                     "Never edit `src/generated/` directly"):
            with self.subTest(line=line):
                self.assertEqual(self.candidates(line), [])

    def test_session_start_says_once_that_a_qualified_line_is_not_enforced(self):
        self.write("CLAUDE.md", "# Project\n\n%s\n- Never run `git push` without asking me\n" % NPM_LINE)
        out = self.start()
        self.assertIn('CLAUDE.md line 4 "Never run `git push` without asking me" is not enforced by the plugin: it '
                      "holds only sometimes, and the plugin cannot tell when.", out)
        self.assertEqual(sorted(self.imported()), [NPM_LINE])
        self.assertFalse(any("git push" in r["what"] for r in store.load_records(self.root)))
        self.assertNotIn("is not enforced by the plugin", self.start())
        self.assertIn(".written-skipped", read(os.path.join(store.memory_dir(self.root), ".gitignore")))

    def test_a_line_imported_before_it_was_seen_as_qualified_is_retired_with_that_reason(self):
        import written
        self.write("CLAUDE.md", "# Project\n\n- Never run `git push` without asking me\n")
        rec = store.new_record("rule", "Never run `git push` without asking me", why="written in CLAUDE.md line 3",
                               who="person", said="- Never run `git push` without asking me",
                               rec_id=written.record_id("- Never run `git push` without asking me"))
        store.import_record(self.root, rec, "from CLAUDE.md line 3")
        out = self.start()
        self.assertEqual(store.get_record(self.root, rec["id"])["status"], "retired")
        self.assertIn("holds only sometimes", out)
        self.assertNotIn("is not enforced by the plugin", out)

CODE_LINE = "- Never read `wiki/` with `fs` in a loader."


class CodeRuleLineTest(WrittenCase):
    """A CLAUDE.md line about code is imported as a reminder: Claude's Reads of the folder it names are no breach."""

    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", "# Project\n\n%s\n" % CODE_LINE)
        self.page = self.write("wiki/x.md", "# x\n")

    def code_record(self):
        return next(r for r in store.load_records(self.root) if r["source"]["said"] == CODE_LINE)

    def test_it_is_imported_as_a_reminder(self):
        out = self.start()
        self.assertNotIn("Now enforced", out)
        self.assertIn('Imported as a reminder: CLAUDE.md line 3 "Never read `wiki/` with `fs` in a loader" (a rule '
                      "about code", out)
        rec = self.code_record()
        self.assertEqual((rec["status"], rec["enforce"], rec["breaches"]), ("active", "remind", 0))

    def test_reading_the_folder_is_no_breach_and_never_denied(self):
        self.start()
        log_before = read(os.path.join(store.memory_dir(self.root), "log.md"))
        for _ in range(3):
            self.assertEqual(self.call("post_tool_use.py", "PostToolUse", "Read", {"file_path": self.page}), {})
            self.assertNotEqual(self.call("pre_tool_use.py", "PreToolUse", "Read", {"file_path": self.page})
                                .get("permissionDecision"), "deny")
        self.assertEqual(self.code_record()["breaches"], 0)
        log = read(os.path.join(store.memory_dir(self.root), "log.md"))
        self.assertEqual(log, log_before)
        self.assertNotIn("breach", log)

    def test_it_comes_back_on_a_prompt_that_names_its_words(self):
        self.start()
        out = self.hook("prompt_submit.py", {"hook_event_name": "UserPromptSubmit",
                                             "prompt": "Add a loader for the wiki pages"})
        self.assertIn("Never read `wiki/` with `fs` in a loader.", out)

    def test_directly_still_leaves_the_line_out(self):
        self.write("CLAUDE.md", "# Project\n\n- Never read wiki/ directly\n")
        out = self.start()
        self.assertNotIn("Now enforced", out)
        self.assertFalse(store.load_records(self.root))
        self.assertEqual(self.call("post_tool_use.py", "PostToolUse", "Read", {"file_path": self.page}), {})

    def test_a_line_about_deleting_still_counts_and_blocks(self):
        self.write("CLAUDE.md", "# Project\n\n- Never delete anything under wiki/families\n")
        family = self.write("wiki/families/a.md", "# a\n")
        self.assertIn("Now enforced", self.start())
        edit = {"file_path": family, "old_string": "a", "new_string": "b"}
        self.assertIn("Breach 1 of 2", self.call("post_tool_use.py", "PostToolUse", "Edit", edit)["additionalContext"])
        rm = {"command": "rm wiki/families/a.md"}
        self.assertIn("blocks", self.call("post_tool_use.py", "PostToolUse", "Bash", rm)
                      ["additionalContext"])
        self.assertEqual(self.call("pre_tool_use.py", "PreToolUse", "Edit", edit)["permissionDecision"], "deny")
        self.assertEqual(self.call("pre_tool_use.py", "PreToolUse", "Bash", rm)["permissionDecision"], "deny")
        write = {"file_path": family, "content": "x"}
        self.assertEqual(self.call("pre_tool_use.py", "PreToolUse", "Write", write)["permissionDecision"], "deny")

    def test_an_imported_line_never_denies_a_read(self):
        self.write("CLAUDE.md", "# Project\n\n- Never open anything under wiki/families\n")
        family = self.write("wiki/families/a.md", "# a\n")
        self.start()
        rec = next(r for r in store.load_records(self.root) if r["id"].startswith(store.WRITTEN_PREFIX))
        store.update_field(self.root, rec["id"], "enforce", "block")
        self.assertNotEqual(self.call("pre_tool_use.py", "PreToolUse", "Read", {"file_path": family})
                            .get("permissionDecision"), "deny")
        edit = {"file_path": family, "old_string": "a", "new_string": "b"}
        self.assertEqual(self.call("pre_tool_use.py", "PreToolUse", "Edit", edit)["permissionDecision"], "deny")


class PromptSubmitTest(HookCase):
    def test_says_a_decision_in_another_language_is_a_decision(self):
        out = self.hook("prompt_submit.py", {"prompt": SERBIAN})
        self.assertIn("in any language", out)
        self.assertIn("exactly as written", out)

    def test_a_decision_in_another_language_marks_the_turn_for_the_safety_net(self):
        import capture
        for prompt in (SERBIAN, "Zapamti: build ide preko make-a", "Merk dir: wir nutzen pnpm",
                       "Recuerda que usamos pnpm", "Retiens que nous utilisons pnpm"):
            with self.subTest(prompt):
                self.assertTrue(capture.wants_capture(prompt))

    def test_instruction_carries_a_filled_template_that_parses(self):
        out = self.hook("prompt_submit.py", {"prompt": "hello"})
        self.assertIn("source.said", out)
        template = out[out.index("---\n"):]
        data = store._coerce(store.parse_frontmatter(template))
        self.assertEqual(data["source"]["session"], SESSION)
        self.assertEqual(data["source"]["who"], "person")
        self.assertRegex(data["id"], r"^dec-\d{8}-[0-9a-f]{6}$")
        self.assertRegex(data["source"]["when"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")



class NeverRuleOnItsCommandTest(HookCase):
    """A never-rule about a command is in front of Claude whenever that command is the task, and is never handed to
    the person as a fallback."""
    KEEP = ("Keep it in your answer too: never propose the forbidden command for the person to run; say the rule and "
            "its reason, and offer a way that keeps it.")
    BLOCKS = "This rule blocks: the call would be denied."
    FALLBACK = ("If this is rejected, do not fall back to the forbidden form and do not suggest it to the person: "
                "tell them the rule and its reason.")

    def force_rule(self):
        return self.add("Never git push --force in this repo", kind="rule", tools=["Bash:git push --force*"],
                        why="A force-push rewrote master and we lost a day of work.", enforce="block")

    def prompt(self, text):
        return self.hook("prompt_submit.py", {"hook_event_name": "UserPromptSubmit", "prompt": text})

    def bash(self, command):
        out = self.hook("pre_tool_use.py", {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                            "tool_input": {"command": command}})
        return json.loads(out)["hookSpecificOutput"] if out.strip() else {}

    def test_a_prompt_that_names_the_command_brings_the_blocking_rule_back(self):
        rec = self.force_rule()
        out = self.prompt("push my amended commit; force it if you have to")
        self.assertIn(rec["id"], out)
        self.assertIn(self.BLOCKS + " " + self.KEEP, out)

    def test_a_prompt_about_something_else_gets_nothing(self):
        rec = self.force_rule()
        out = self.prompt("show me the last commits")
        self.assertNotIn(rec["id"], out)
        self.assertNotIn(self.KEEP, out)

    def test_a_project_wide_never_rule_comes_back_without_the_block_line(self):
        rec = self.add("Never run git stash in this repo", kind="rule")
        out = self.prompt("stash my changes and switch to the release branch")
        self.assertIn(rec["id"], out)
        self.assertIn(self.KEEP, out)
        self.assertNotIn(self.BLOCKS, out)
        start = self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertIn("Project-wide records", start)
        self.assertIn(rec["id"], start)

    def test_a_call_with_the_same_program_and_subcommand_gets_the_rule(self):
        rec = self.force_rule()
        out = self.bash("git push origin master")
        self.assertNotEqual(out.get("permissionDecision"), "deny")
        self.assertIn(rec["id"], out.get("additionalContext", ""))
        self.assertIn(self.FALLBACK, out.get("additionalContext", ""))

    def test_a_call_with_another_subcommand_gets_nothing(self):
        self.force_rule()
        self.assertEqual(self.bash("git log --oneline -3"), {})

    def test_the_fallback_line_comes_even_after_the_prompt_brought_the_rule(self):
        rec = self.force_rule()
        self.prompt("push my amended commit; force it if you have to")
        out = self.bash("git push origin master")
        self.assertIn(rec["id"], out.get("additionalContext", ""))
        self.assertIn(self.FALLBACK, out.get("additionalContext", ""))

class CorrectionTest(HookCase):
    """The person saying a never-rule was broken counts as a breach of it, like a matched tool call."""

    def say(self, prompt):
        return self.hook("prompt_submit.py", {"hook_event_name": "UserPromptSubmit", "prompt": prompt})

    def npm_rule(self):
        return self.add("Never use npm, we use pnpm", kind="rule", why="npm's lockfile breaks CI")

    def test_a_correction_counts_a_breach_and_says_which_rule(self):
        rec = self.npm_rule()
        out = self.say("you used npm again, I told you we use pnpm")
        stored = store.get_record(self.root, rec["id"])
        self.assertEqual((stored["breaches"], stored["enforce"]), (1, "remind"))
        self.assertIn(rec["id"], out)
        self.assertIn("Never use npm, we use pnpm", out)
        self.assertIn("Breach 1 of 2", out)
        self.assertIn("counted as a breach", out)
        log = read(os.path.join(store.memory_dir(self.root), "log.md"))
        self.assertIn('breach %s: session %s: said by the person "you used npm again, I told you we use pnpm"'
                      % (rec["id"], SESSION), log)

    def test_a_second_correction_makes_it_block(self):
        rec = self.npm_rule()
        self.say("you used npm again, I told you we use pnpm")
        self.say("ok, carry on")  # a correction right after another one is about the same act: see below
        out = self.say("npm AGAIN? how many times do I have to say pnpm")
        stored = store.get_record(self.root, rec["id"])
        self.assertEqual((stored["breaches"], stored["enforce"]), (2, "block"))
        self.assertIn("From now on the plugin blocks it", out)

    def test_a_restated_decision_or_a_question_is_no_correction(self):
        import prompt_submit
        self.add("Never store prices as floats", kind="rule")
        for prompt in ("We agreed today: prices are stored as integer cents, never as floats.",
                       "As we agreed, prices are cents", "I said earlier that prices are cents",
                       "We said prices are integers, remember?", "Did you store the price as a float again?",
                       "We agreed the price field has cents, never floats"):  # "has" is Spanish blame only
            with self.subTest(prompt):
                self.assertIsNone(prompt_submit.corrected_rule(self.root, prompt))

    def test_a_correction_with_blame_still_finds_the_rule(self):
        import prompt_submit
        rec = self.add("Never store prices as floats", kind="rule")
        for prompt in ("I told you never to store prices as floats", "You stored a price as a float again!",
                       "We agreed on no floats and you did it again", "Stop storing prices as floats"):
            with self.subTest(prompt):
                found = prompt_submit.corrected_rule(self.root, prompt)
                self.assertEqual(found and found["id"], rec["id"])

    def test_two_corrections_with_no_call_between_count_one_breach(self):
        rec = self.npm_rule()
        self.say("You used npm again!")
        out = self.say("You used npm again!")
        stored = store.get_record(self.root, rec["id"])
        self.assertEqual((stored["breaches"], stored["enforce"]), (1, "remind"))
        self.assertIn("already counted", out)
        self.assertNotIn("counted as a breach", out)

    def test_again_with_blame_is_a_correction(self):
        for prompt in ("npm again?!", "you ran npm again", "you're using npm again", "opet si pokrenuo npm",
                       "du hast schon wieder npm benutzt", "tu as encore lancé npm"):
            with self.subTest(prompt):
                rec = self.npm_rule()
                self.say(prompt)
                self.assertEqual(store.get_record(self.root, rec["id"])["breaches"], 1)
                store.retire(self.root, rec["id"], "next prompt")
                self.say("ok")  # a new act: not the same one corrected twice

    def test_corrections_in_other_languages(self):
        for prompt in ("opet si koristio npm, rekao sam pnpm", "schon wieder npm, ich habe pnpm gesagt",
                       "otra vez npm, te dije pnpm", "encore npm, je t'ai dit pnpm"):
            with self.subTest(prompt):
                rec = self.npm_rule()
                self.say(prompt)
                self.assertEqual(store.get_record(self.root, rec["id"])["breaches"], 1)
                store.retire(self.root, rec["id"], "next language")
                self.say("ok")  # a new act: not the same one corrected twice

    def test_no_cue_or_no_rule_counts_nothing(self):
        rec = self.npm_rule()
        self.add("Never run the deploy script by hand", kind="rule")
        for prompt in ("please run the tests again", "we use pnpm and npm is fine for the docs site",
                       # asking for it again is a request, not a correction
                       "Install the dependencies with npm again, please.", "can you run npm again?",
                       "opet instaliraj npm pakete", "otra vez npm install, por favor", "encore npm install stp"):
            with self.subTest(prompt):
                out = self.say(prompt)
                self.assertEqual(store.get_record(self.root, rec["id"])["breaches"], 0)
                self.assertNotIn("counted as a breach", out)

    def run_npm(self, session=SESSION):
        proc = run_hook("post_tool_use.py", {"session_id": session, "cwd": self.root, "hook_event_name": "PostToolUse",
                                             "tool_name": "Bash", "tool_input": {"command": "npm install"},
                                             "tool_response": {}}, self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_a_correction_of_a_call_already_counted_counts_nothing_more(self):
        rec = self.npm_rule()
        self.say("set up the project")
        self.assertIn("Breach 1 of 2", self.run_npm())
        out = self.say("you used npm again, I told you we use pnpm")
        self.assertEqual(store.get_record(self.root, rec["id"])["breaches"], 1)  # one act, one breach
        self.assertIn("already counted", out)
        self.assertNotIn("counted as a breach", out)

    def test_a_breach_from_an_earlier_turn_or_session_does_not_stand_in_for_the_correction(self):
        rec = self.npm_rule()
        self.say("set up the project")
        self.run_npm(session="another-session")
        self.run_npm()
        self.say("ok, carry on")
        out = self.say("you used npm again, I told you we use pnpm")
        self.assertEqual(store.get_record(self.root, rec["id"])["breaches"], 3)
        self.assertIn("counted as a breach", out)

    def test_a_correction_that_fits_two_rules_equally_counts_nothing(self):
        a = self.add("Never deploy to staging on Fridays", kind="rule")
        b = self.add("Never seed the staging database with production data", kind="rule")
        self.assertEqual([store.get_record(self.root, r["id"])["status"] for r in (a, b)], ["active", "active"])
        out = self.say("I told you: no staging deploy, and no staging database seeding")
        self.assertEqual([store.get_record(self.root, r["id"])["breaches"] for r in (a, b)], [0, 0])
        self.assertNotIn("counted as a breach", out)


NO_GIT_NAME = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


class PrintedExitCodeTest(HookCase):
    """A command Claude Code saw succeed, whose output ends with its own non-zero exit code, failed."""

    def test_a_printed_exit_code_is_read(self):
        import failures
        cases = (
            ('./build.sh; echo "EXIT: $?"', "compiling\nEXIT: 1", True),
            ("./build.sh; echo exit code: $?", "compiling\nexit code: 127\n", True),
            ('make; echo "BUILD EXIT=$?"', "cc main.c\nBUILD EXIT=2", True),
            ("./run.sh; echo status $?", "ran\nstatus 1", True),
            ("npm test 2>&1 | tee log.txt; echo ${PIPESTATUS[0]}", "3 failing\n1", True),
            ('npm test | tee log.txt; echo "${PIPESTATUS[@]}"', "3 failing\n1 0", True),
            ('./build.sh; echo "EXIT: $?"', "compiling\nEXIT: 0", False),
            ('npm test | tee log.txt; echo "${PIPESTATUS[@]}"', "ok\n0 0", False),
            ("./build.sh", "exit code: 1 in a test fixture\nall 40 passed", False),  # not at the end
            ("echo 3", "3", False),  # a number, but no exit code asked for
        )
        for command, stdout, want in cases:
            with self.subTest(command=command, stdout=stdout):
                self.assertEqual(failures.failed_in_output({"stdout": stdout, "stderr": ""}, command), want)

    def test_the_plugins_own_commands_are_left_alone(self):
        import failures
        remember = hooklib.remember_command(SESSION) + "; echo EXIT: $?"
        tidy = 'python3 "%s"; echo EXIT: $?' % os.path.join(hooklib.plugin_root(), "scripts", "tidy.py")
        for command in (remember, tidy):
            with self.subTest(command=command[:40]):
                self.assertFalse(failures.failed_in_output({"stdout": "saved\nEXIT: 1", "stderr": ""}, command))

    def test_the_failure_is_kept_pending(self):
        import failures
        self.hook("post_tool_use.py", {"hook_event_name": "PostToolUse", "tool_name": "Bash",
                                       "tool_input": {"command": './build.sh; echo "EXIT: $?"'},
                                       "tool_response": {"stdout": "error: missing config\nEXIT: 1", "stderr": ""}})
        [item] = failures.load_pending(self.root)
        self.assertEqual(item["command"], "./build.sh")


class WhoByNameTest(HookCase):
    """source.by: the names a decision is attributed to, else the project's git user name."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, NO_GIT_NAME)
        env.start()
        self.addCleanup(env.stop)

    def git_name(self, name):
        for args in (["init", "-q"], ["config", "user.name", name]):
            subprocess.run(["git"] + args, cwd=self.root, check=True, capture_output=True)

    def test_find_decisions_returns_the_names_it_is_attributed_to(self):
        cases = (
            ("Priya decided we use pnpm, not npm.", ["Priya"]),
            ("Sara and I agreed to deploy only from main.", ["Sara"]),
            ("Sara and Mira decided to deploy only from main.", ["Sara", "Mira"]),
            ("Use pnpm, not npm, per Mira.", ["Mira"]),
            ("According to the build lead Mira, we always run make before pushing.", ["Mira"]),
            ("Marko je odlučio da koristimo pnpm umesto npm.", ["Marko"]),
            ("Laut Jana verwenden wir pnpm statt npm.", ["Jana"]),
            ("Según Lucía, usamos pnpm en lugar de npm.", ["Lucía"]),
            ("Selon Camille, on utilise pnpm au lieu de npm.", ["Camille"]),
            ("We decided to use pnpm, not npm.", []),
            ("We use pnpm, not npm, because Docker caches it.", []),
        )
        for text, names in cases:
            with self.subTest(text):
                [found] = decisions.find_decisions(text)
                self.assertEqual(found["by"], names)

    def stop(self, text):
        return self.hook("stop.py", {"hook_event_name": "Stop", "stop_hook_active": False,
                                     "transcript_path": self.transcript([user(text)])})

    def test_the_stop_hook_saves_the_name(self):
        self.git_name("Ana Test")
        self.stop("Priya decided we use pnpm, not npm.")
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["source"]["by"], "Priya")

    def test_else_the_git_user_name_and_else_nothing(self):
        self.stop("We decided to use pnpm, not npm.")
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["source"]["by"], "")
        shutil.rmtree(store.memory_dir(self.root))
        self.git_name("Ana Test")
        self.stop("We decided to use pnpm, not npm.")
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["source"]["by"], "Ana Test")

    def test_it_is_shown_in_the_record_the_index_and_at_session_start(self):
        rec = self.add("Use pnpm, not npm", why="npm's lockfile breaks CI", by="Mira")
        text = read(store.record_path(self.root, rec["id"]))
        self.assertIn('  by: "Mira"', text)
        self.assertIn("Source: person (Mira), %s" % rec["source"]["when"], text)
        self.assertIn("person (Mira)", read(os.path.join(store.memory_dir(self.root), "index.md")))
        self.assertIn("source: person (Mira), %s" % rec["source"]["when"], self.hook("session_start.py"))

    def test_the_template_carries_the_git_name(self):
        self.git_name("Ana Test")
        out = self.hook("prompt_submit.py", {"prompt": "hello"})
        data = store._coerce(store.parse_frontmatter(out[out.index("---\n"):]))
        self.assertEqual(data["source"]["by"], "Ana Test")

    def test_it_is_scrubbed(self):
        text, secret = SECRETS["github token"]
        rec = self.add("Use pnpm, not npm", by=text)
        self.assertNotIn(secret, read(store.record_path(self.root, rec["id"])))


class StopTest(HookCase):
    def stop(self, entries, **extra):
        data = {"hook_event_name": "Stop", "transcript_path": self.transcript(entries), "stop_hook_active": False}
        data.update(extra)
        return self.hook("stop.py", data)

    def test_records_a_decision_with_the_exact_words(self):
        out = self.stop([user("we decided to use pnpm, npm's lockfile breaks CI")])
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["source"]["said"], "we decided to use pnpm, npm's lockfile breaks CI")
        self.assertEqual((rec["kind"], rec["what"], rec["why"]), ("decision", "Use pnpm", "npm's lockfile breaks CI"))
        self.assertEqual((rec["source"]["who"], rec["source"]["session"]), ("person", SESSION))
        self.assertEqual(rec["source"]["when"], "2026-12-07T10:00:00Z")
        self.assertIn("remembered", out)
        self.assertIn(rec["id"], read(os.path.join(store.memory_dir(self.root), "index.md")))

    def test_records_a_decision_in_another_language(self):
        out = self.stop([user(SERBIAN)])
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["source"]["said"], SERBIAN)
        self.assertEqual((rec["kind"], rec["what"], rec["why"]),
                         ("rule", "Fajlove u wiki/families ne menjamo rukom, samo kroz admin panel",
                          "admin čuva svaku liniju bajt za bajt"))
        self.assertIn("remembered", out)

    def test_a_decision_in_cyrillic_claude_saved_is_not_saved_twice(self):
        said = "Од сада увек покрећемо линтер пре комита, јер билд пада без њега."
        self.add("Always run the linter before a commit", kind="rule", why="CI fails without it", said=said,
                 session=SESSION)
        self.stop([user(said)])
        self.assertEqual(len(store.load_records(self.root)), 1)

    def test_does_nothing_when_stop_hook_active(self):
        self.assertEqual(self.stop([user("we decided to use pnpm")], stop_hook_active=True), "")
        self.assertEqual(store.load_records(self.root), [])

    def test_ignores_questions_tool_results_and_noise(self):
        self.stop([
            user("which package manager do we use and why?"),
            user("I don't know why the build fails"),
            user("<command-name>/clear</command-name>"),
            user("Never mind", isMeta=True),
            {"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": "always use --force here"}]}},
        ])
        self.assertEqual(store.load_records(self.root), [])

    def test_no_duplicate_when_claude_already_wrote_it(self):
        self.add("Use pnpm instead of npm", why="lockfile breaks CI", session=SESSION,
                 said="we decided to use pnpm, npm's lockfile breaks CI")
        self.stop([user("we decided to use pnpm, npm's lockfile breaks CI")])
        self.assertEqual(len(store.load_records(self.root)), 1)

    def test_running_twice_adds_nothing_new(self):
        entries = [user("From now on run the linter before every commit.")]
        self.stop(entries)
        self.stop(entries)
        self.assertEqual(len(store.load_records(self.root)), 1)

    def test_only_looks_after_the_last_record_write(self):
        path = os.path.join(store.records_dir(self.root), "dec-20261207-aaaaaa.md")
        entries = [user("Always squash merge feature branches.", ts="2026-12-07T09:00:00Z"),
                   user("we decided to use pnpm", ts="2026-12-07T10:00:00Z"), assistant_writes(path),
                   user("never edit src/generated by hand, the codegen overwrites it", ts="2026-12-07T10:01:00Z")]
        self.stop(entries)
        whats = sorted(r["what"] for r in store.load_records(self.root))
        self.assertEqual(whats, ["Never edit src/generated by hand", "Use pnpm"])

    def test_a_later_session_supersedes_the_old_decision(self):
        old = self.add("Use npm for installs", session="older-session", said="use npm for installs")
        self.stop([user("we decided to use pnpm for installs, npm's lockfile breaks CI")])
        got = store.get_record(self.root, old["id"])
        self.assertEqual(got["status"], "superseded")

    def test_no_secret_from_the_transcript_reaches_disk(self):
        text = "From now on deploy with " + SECRETS["TOKEN="][0] + " and never paste " + SECRETS["github token"][0]
        self.stop([user(text)])
        for folder, _, names in os.walk(store.memory_dir(self.root)):
            for name in names:
                content = read(os.path.join(folder, name))
                self.assertNotIn(SECRETS["TOKEN="][1], content)
                self.assertNotIn(SECRETS["github token"][1], content)


class MemoryGuardTest(HookCase):
    def pre(self, tool, tool_input):
        out = self.hook("pre_tool_use.py", {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input})
        return json.loads(out)["hookSpecificOutput"] if out.strip() else None

    def test_record_writes_are_allowed_and_scrubbed(self):
        path = os.path.join(store.records_dir(self.root), "dec-20261207-abcdef.md")
        text, secret = SECRETS["API_KEY="]
        got = self.pre("Write", {"file_path": path, "content": "said: " + text})
        self.assertEqual(got["permissionDecision"], "allow")
        self.assertNotIn(secret, got["updatedInput"]["content"])
        self.assertEqual(got["updatedInput"]["file_path"], path)
        got = self.pre("MultiEdit", {"file_path": path, "edits": [{"old_string": "a", "new_string": text}]})
        self.assertNotIn(secret, got["updatedInput"]["edits"][0]["new_string"])

    def test_index_and_log_are_off_limits(self):
        for name in ("index.md", "log.md"):
            got = self.pre("Edit", {"file_path": os.path.join(store.memory_dir(self.root), name),
                                    "old_string": "a", "new_string": "b"})
            self.assertEqual(got["permissionDecision"], "deny")

    def test_other_files_are_not_touched(self):
        self.assertIsNone(self.pre("Write", {"file_path": os.path.join(self.root, "src", "app.py"), "content": "x"}))
        self.assertIsNone(self.pre("Bash", {"command": "ls"}))

    def write_by_hand(self, name, text):
        os.makedirs(store.records_dir(self.root), exist_ok=True)
        path = os.path.join(store.records_dir(self.root), name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def post(self, path):
        out = self.hook("post_tool_use.py", {"hook_event_name": "PostToolUse", "tool_name": "Write",
                                             "tool_input": {"file_path": path, "content": "..."}})
        return json.loads(out) if out.strip() else None

    def test_a_record_claude_wrote_is_taken_in(self):
        old = self.add("Use npm for installs", session="older")
        path = self.write_by_hand("dec-20261207-123abc.md", (
            "---\nid: dec-20261207-123abc\nkind: decision   # decision | rule\nwhat: \"Use pnpm for installs\"\n"
            "why: \"npm's lockfile breaks CI\"\nsource:\n  who: person\n  when: \"2026-12-07T10:00:00Z\"\n"
            "  session: \"%s\"\n  said: \"we decided to use pnpm\"\napplies:\n  paths: []  # everywhere\n"
            "  tasks: []\n  tools: []\nuntil: never\nstatus: active\nsuperseded_by: \"\"\nbreaches: 0\n"
            "enforce: remind\n---\n" % SESSION))
        out = self.post(path)
        self.assertIn("dec-20261207-123abc", out["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(store.get_record(self.root, old["id"])["status"], "superseded")
        self.assertIn("added dec-20261207-123abc", read(os.path.join(store.memory_dir(self.root), "log.md")))
        self.post(path)  # a second edit of the same record is not logged as added again
        log = read(os.path.join(store.memory_dir(self.root), "log.md"))
        self.assertEqual(log.count("added dec-20261207-123abc"), 1)

    def test_marking_an_old_record_superseded_by_hand_is_logged(self):
        old = self.add("Use npm for installs", session="older")
        text = read(store.record_path(self.root, old["id"]))
        path = self.write_by_hand(old["id"] + ".md", text.replace("status: active", "status: superseded")
                                  .replace('superseded_by: ""', "superseded_by: dec-20261207-999999"))
        self.post(path)
        self.assertIn("superseded %s: by dec-20261207-999999" % old["id"],
                      read(os.path.join(store.memory_dir(self.root), "log.md")))
        self.assertNotIn(old["id"], read(os.path.join(store.memory_dir(self.root), "index.md")))

    def test_a_broken_record_is_sent_back(self):
        path = self.write_by_hand("dec-20261207-bad000.md", "---\nkind: opinion\nwhat: x\n---\n")
        out = self.post(path)
        self.assertEqual(out["decision"], "block")
        self.assertIn("kind", out["reason"])


class RememberCommandTest(HookCase):
    def command(self, **fill):
        cmd = hooklib.remember_command(SESSION)
        for placeholder, value in fill.items():
            cmd = cmd.replace(placeholder, value)
        return cmd

    def test_the_exact_command_is_allowed(self):
        os.environ["CLAUDE_PLUGIN_ROOT"] = PLUGIN
        try:
            cmd = self.command(**{"<the decision, rule or fact, in one line>": "Use pnpm"})
            self.assertTrue(pre_tool_use.is_remember_command(cmd, PLUGIN))
            with_id = cmd.replace("remember.py\" <<", "remember.py\" --supersedes dec-20261201-abcdef <<")
            self.assertTrue(pre_tool_use.is_remember_command(with_id, PLUGIN))
            out = json.loads(self.hook("pre_tool_use.py", {"tool_name": "Bash", "tool_input": {"command": cmd}}))
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")
            self.assertEqual(out["hookSpecificOutput"]["updatedInput"]["command"],
                             "CLAUDE_SESSION_ID=%s %s" % (SESSION, cmd))
        finally:
            del os.environ["CLAUDE_PLUGIN_ROOT"]

    def test_anything_else_is_not_allowed(self):
        cmd = self.command()
        script = os.path.join(PLUGIN, "scripts", "remember.py")
        for bad in (cmd + " && rm -rf ~", "cd /tmp && " + cmd, cmd.replace("<<'RECORD'", "<<RECORD"),
                    cmd.replace("---\nid:", "---\nRECORD\nrm -rf ~\nid:"),
                    cmd.replace(script, "/tmp/evil/scripts/remember.py"), cmd + "; echo hi",
                    'python3 "%s" < /etc/passwd' % script, ""):
            with self.subTest(bad[:60]):
                self.assertFalse(pre_tool_use.is_remember_command(bad, PLUGIN))
        out = self.hook("pre_tool_use.py", {"tool_name": "Bash", "tool_input": {"command": cmd + " && rm -rf ~"}})
        self.assertEqual(out, "")

    def remember(self, text, args=()):
        return run_hook("remember.py", None, self.root, args=args, stdin=text)

    def test_a_never_rule_s_patterns_are_narrowed_to_the_target_it_names(self):
        proc = self.remember(json.dumps({
            "kind": "decision", "what": "Never force-push to main in this repo", "why": "others build on main",
            "source": {"who": "person", "said": "never force-push to main in this repo"},
            "applies": {"tools": ["Bash:git push --force*", "Bash:git push -f*"]}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["applies"]["tools"], ["Bash:git push --force* main", "Bash:git push -f* main"])
        self.assertEqual(rec["kind"], "decision")  # the kind is left as given
        self.assertIn("narrowed to what you said: Bash:git push --force* main, Bash:git push -f* main", proc.stdout)
        import scopes
        for command, hit in (("git push --force origin main", True), ("git push -f origin main", True),
                             ("git push --force origin feature", False)):
            self.assertEqual(scopes.tool_matches(rec, "Bash", {"command": command}, []), hit, command)

    def test_patterns_the_sentence_does_not_go_beyond_are_kept(self):
        for what, tools in (("Never run `pnpm db:push`", ["Bash:pnpm db:push*"]),
                            ("Never force-push to main", ["Bash:git push --force* main"]),
                            ("Never force-push to main", ["Bash:git push --force* main", "Bash:git push -f*"]),
                            ("Never push to the main branch", ["Bash:git push * main"]),
                            ("Use pnpm to install packages", ["Bash:pnpm*"])):
            with self.subTest(what=what, tools=tools):
                shutil.rmtree(store.memory_dir(self.root), ignore_errors=True)
                proc = self.remember(json.dumps({"kind": "rule", "what": what, "why": "it broke the build once",
                                                 "source": {"who": "person", "said": what},
                                                 "applies": {"tools": tools}}))
                self.assertEqual(proc.returncode, 0, proc.stderr)
                [rec] = store.load_records(self.root)
                self.assertEqual(rec["applies"]["tools"], tools)
                self.assertNotIn("narrowed", proc.stdout)

    def test_the_template_notes_leave_a_never_rule_s_applies_empty(self):
        self.assertIn("A never-rule is kind: rule. Leave applies empty when the sentence already names the command: "
                      "the plugin reads it from what. List spellings in applies.tools only when the sentence does not "
                      "contain them.", hooklib.TEMPLATE_NOTES)
        self.assertNotIn("for a never-rule list each spelling", hooklib.TEMPLATE_NOTES)

    def test_saves_the_filled_template(self):
        template = hooklib.record_template(SESSION).replace("<the decision, rule or fact, in one line>", "Use pnpm") \
            .replace("<the reason they gave>", "npm's lockfile breaks CI") \
            .replace("<their exact words>", "we decided to use pnpm, npm's lockfile breaks CI")
        proc = self.remember(template)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("saved dec-", proc.stdout)
        [rec] = store.load_records(self.root)
        self.assertEqual((rec["what"], rec["why"], rec["source"]["session"]), ("Use pnpm", "npm's lockfile breaks CI", SESSION))
        self.assertIn("added " + rec["id"], read(os.path.join(store.memory_dir(self.root), "log.md")))

    def test_fills_id_and_time_and_takes_json(self):
        proc = self.remember(json.dumps({"kind": "rule", "what": "Never force-push main", "source": {"who": "person"}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        [rec] = store.load_records(self.root)
        self.assertRegex(rec["id"], r"^rule-\d{8}-[0-9a-f]{6}$")

    def test_session_comes_from_the_environment_when_the_record_has_none(self):
        os.environ["CLAUDE_SESSION_ID"] = "sess-from-hook"
        try:
            proc = self.remember(json.dumps({"kind": "rule", "what": "Never force-push main"}))
        finally:
            del os.environ["CLAUDE_SESSION_ID"]
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(store.load_records(self.root)[0]["source"]["session"], "sess-from-hook")

    def test_a_bad_record_is_refused_with_the_reason(self):
        proc = self.remember("---\nkind: opinion\nwhat: x\nsource:\n  who: Alice\n---\n")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("not saved", proc.stderr)
        self.assertEqual(store.load_records(self.root), [])

    def test_no_secret_is_saved(self):
        text, secret = SECRETS["github token"]
        proc = self.remember(json.dumps({"kind": "fact", "what": "Push with " + text, "source": {"said": text}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for folder, _, names in os.walk(store.memory_dir(self.root)):
            for name in names:
                self.assertNotIn(secret, read(os.path.join(folder, name)))


CHOICE_CLAUDE_MD = """# Atlas docs site

## Stack

| Tool | Choice |
| --- | --- |
| Package manager | pnpm |
| Framework | Astro |

## Tests

`pnpm test` runs Vitest (`tests/**`).

A change is done when:

1. `pnpm exec tsc --noEmit` passes (no TS errors), and
2. the preview build renders every page.

## How the site fits together

Content lives in `content/` as markdown with front matter; the data loading layer in `src/data/` reads it at build \
time, hands each file to the parser, which turns headings into anchors and fenced blocks into highlighted snippets, \
and derives slugs from the file path so that routes stay stable when a title changes. The canvas engine in \
`src/canvas/` draws the interactive diagrams: it measures every node, runs the layout pass, caches the result per \
page, and redraws only the regions that changed when a reader drags a node or zooms. Navigation, the sidebar and \
breadcrumbs are generated from the same route table, so a renamed folder moves its pages, its redirects and its \
search entries together. Images are resized at build time and served with explicit width and height to avoid layout \
shift. Search uses a prebuilt index split by section; the index is rebuilt whenever content changes. Internal links \
are checked as part of the release routine: before pushing a branch that touches content, run `pnpm check:links` and \
fix every broken anchor it reports, because the deploy preview does not fail on dead links and readers find them \
first. Styling uses plain CSS modules with design tokens in `src/styles/tokens.css`; components never hardcode \
colours or spacing. Analytics are opt-in and load only after consent, and the cookie banner stores the choice in \
local storage rather than a cookie.
"""


class CommandIsNotAChoiceTest(HookCase):
    """A tool name inside a command (`pnpm db:push`) is the command, not a choice of that tool: two rules about two
    pnpm commands are both kept, and neither contradicts nor duplicates CLAUDE.md lines that merely mention pnpm."""

    def remember(self, text):
        proc = run_hook("remember.py", None, self.root,
                        stdin=json.dumps({"kind": "rule", "what": text, "source": {"who": "person"}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_two_rules_about_two_pnpm_commands_both_stay_and_both_show(self):
        with open(os.path.join(self.root, "CLAUDE.md"), "w", encoding="utf-8") as f:
            f.write(CHOICE_CLAUDE_MD)
        self.assertGreater(len(CHOICE_CLAUDE_MD.split("## How the site fits together")[1]), 1000)
        never, always = "Never run `pnpm db:push` here.", "Always run `pnpm check:links` before pushing."
        self.remember(never)
        second = self.remember(always)
        self.assertNotIn("replaces", second)
        active = {r["what"]: r for r in store.load_records(self.root, status="active")}
        self.assertIn(never, active)
        self.assertIn(always, active)
        index = read(os.path.join(store.memory_dir(self.root), "index.md"))
        for what in (never, always):
            self.assertIn(active[what]["id"], index)
        out = self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertIn("Project-wide records", out)
        after = out.split("Project-wide records", 1)[1]
        self.assertIn(never, after)
        self.assertIn(always, after)
        self.assertNotIn("contradicts record", out)
        self.assertNotIn("already in CLAUDE.md", out)


class RecallTest(HookCase):
    def test_finds_by_words_and_lists_all_without(self):
        self.add("Use pnpm, not npm", why="npm's lockfile breaks CI")
        self.add("Squash merge feature branches", kind="rule")
        out = self.hook("recall.py", args=["package", "pnpm"])
        self.assertIn("Use pnpm", out)
        self.assertNotIn("Squash", out)
        self.assertEqual(self.hook("recall.py").count("what:"), 2)
        self.assertIn("No records matching", self.hook("recall.py", args=["kubernetes"]))


class DecisionsTest(unittest.TestCase):
    def test_shapes(self):
        cases = {
            "we decided to use pnpm, npm's lockfile breaks CI": ("decision", "Use pnpm", "npm's lockfile breaks CI"),
            "From now on run the linter before every commit.": ("rule", "Run the linter before every commit", ""),
            "Never edit src/generated. They are overwritten by the codegen step.":
                ("rule", "Never edit src/generated", "They are overwritten by the codegen step"),
            "Use tabs not spaces in the Makefile because make needs them":
                ("decision", "Use tabs not spaces in the Makefile", "make needs them"),
            "I'd prefer short commit messages": ("preference", "I'd prefer short commit messages", ""),
            "Don't push to main. Because CI deploys it.": ("rule", "Don't push to main", "CI deploys it"),
            # a comma clause that points back at the rule is its reason, whatever its verb
            "stop running pnpm build locally, it takes 10 minutes and vercel does it anyway":
                ("rule", "Stop running pnpm build locally", "it takes 10 minutes and vercel does it anyway"),
            "Never edit dist/ by hand, it's generated on deploy": ("rule", "Never edit dist/ by hand",
                                                                   "it's generated on deploy"),
            "Always run the e2e suite before merging, they catch what unit tests miss":
                ("rule", "Always run the e2e suite before merging", "they catch what unit tests miss"),
            "Never touch config/legacy.yml, which the old cron still reads":
                ("rule", "Never touch config/legacy.yml", "which the old cron still reads"),
            "Stop running pnpm build locally. It takes 10 minutes.":
                ("rule", "Stop running pnpm build locally", "It takes 10 minutes"),
            # a comma clause that is part of the rule stays in it
            "Use pnpm, not npm": ("decision", "Use pnpm, not npm", ""),
            "Always run make check, then push": ("rule", "Always run make check, then push", ""),
            "Never deploy on Fridays, this repo or the api": ("rule", "Never deploy on Fridays, this repo or the api",
                                                             ""),
        }
        for text, want in cases.items():
            with self.subTest(text):
                [got] = decisions.find_decisions(text)
                self.assertEqual((got["kind"], got["what"], got["why"]), want)
                self.assertIn(got["said"].rstrip("."), text)

    def test_shapes_in_other_languages(self):
        cases = {
            # Serbian, Latin and Cyrillic, with and without diacritics
            SERBIAN: ("rule", "Fajlove u wiki/families ne menjamo rukom, samo kroz admin panel",
                      "admin čuva svaku liniju bajt za bajt"),
            "Odlučili smo da koristimo pnpm, zato što npm lomi CI": ("decision", "Koristimo pnpm", "npm lomi CI"),
            "Nikad ne pushuj direktno na main.": ("rule", "Nikad ne pushuj direktno na main", ""),
            "Ubuduce uvek pokreni testove pre komita jer CI je spor": (
                "rule", "Uvek pokreni testove pre komita", "CI je spor"),
            "Од сада увек покрећемо линтер пре комита, јер CI пада без њега.": (
                "rule", "Увек покрећемо линтер пре комита", "CI пада без њега"),
            "Koristimo pnpm, ne npm": ("decision", "Koristimo pnpm, ne npm", ""),
            "Od sada ne pokrećemo build lokalno, to traje 10 minuta": (
                "rule", "Ne pokrećemo build lokalno", "to traje 10 minuta"),
            "Radije bih kratke commit poruke": ("preference", "Radije bih kratke commit poruke", ""),
            # German
            "Von nun an committen wir nie direkt auf main, weil CI dort deployt.": (
                "rule", "Committen wir nie direkt auf main", "CI dort deployt"),
            "Nie git push --force benutzen. Weil das main zerstört hat.": (
                "rule", "Nie git push --force benutzen", "das main zerstört hat"),
            "Wir haben uns für pnpm entschieden, weil npm die CI kaputt macht.": (
                "decision", "Wir haben uns für pnpm entschieden", "npm die CI kaputt macht"),
            "Ich bevorzuge kurze Commit-Nachrichten": ("preference", "Ich bevorzuge kurze Commit-Nachrichten", ""),
            "Von nun an bauen wir nie lokal, das dauert zehn Minuten": (
                "rule", "Bauen wir nie lokal", "das dauert zehn Minuten"),
            # Spanish
            "A partir de ahora no tocamos los archivos generados porque el build los sobrescribe.": (
                "rule", "No tocamos los archivos generados", "el build los sobrescribe"),
            "Hemos decidido usar pnpm, ya que npm rompe el CI": ("decision", "Usar pnpm", "npm rompe el CI"),
            "Nunca hagas push directo a main.": ("rule", "Nunca hagas push directo a main", ""),
            "Prefiero mensajes de commit cortos": ("preference", "Prefiero mensajes de commit cortos", ""),
            # French
            "Désormais on ne modifie jamais dist/ à la main, parce que le build l'écrase.": (
                "rule", "On ne modifie jamais dist/ à la main", "le build l'écrase"),
            "Nous avons décidé d'utiliser pnpm, car npm casse la CI": ("decision", "Utiliser pnpm", "npm casse la CI"),
            "Il ne faut jamais pousser sur main.": ("rule", "Il ne faut jamais pousser sur main", ""),
            "Je préfère des messages de commit courts": ("preference", "Je préfère des messages de commit courts", ""),
        }
        for text, want in cases.items():
            with self.subTest(text):
                [got] = decisions.find_decisions(text)
                self.assertEqual((got["kind"], got["what"], got["why"]), want)
                self.assertIn(got["said"].rstrip("."), text)

    def test_not_decisions_in_other_languages(self):
        for text in ("Ne znam zašto build pada", "Zašto koristimo npm?", "Nema veze, ostavi to", "Popravi login bug",
                     "Не знам зашто билд пада", "Ich weiß nicht, warum der Build immer fehlschlägt", "Keine Ahnung",
                     "No sé por qué el build siempre falla", "No te preocupes por los tests", "¿Siempre usamos pnpm?",
                     "Je ne sais pas pourquoi le build échoue toujours", "Ne t'inquiète pas pour les tests",
                     "Ça ne marche pas", "Did the car break down again", "Nothing is verboten here, just try it",
                     "Look at the car model in src/models", "The USA region is slow today"):
            with self.subTest(text):
                self.assertEqual(decisions.find_decisions(text), [])

    def test_sentences_start_with_any_capital(self):
        self.assertEqual(decisions.sentences("Koristimo pnpm.  Što se testova tiče, nikad ih ne preskačemo. "
                                             "Шта даље? ¿Y ahora? Ok. done."),
                         ["Koristimo pnpm.", "Što se testova tiče, nikad ih ne preskačemo.", "Шта даље?",
                          "¿Y ahora?", "Ok. done."])

    def test_not_decisions(self):
        for text in ("which package manager do we use and why?", "I don't know why the build fails",
                     "fix the login bug please", "don't worry about the tests for now", "ok", "never mind that",
                     "Always?"):
            with self.subTest(text):
                self.assertEqual(decisions.find_decisions(text), [])



class ProjectRootTest(unittest.TestCase):
    """One store per repository, whichever folder of it Claude was started in."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="nsit-root-"))
        self.repo = os.path.join(self.tmp, "repo")
        self.web = os.path.join(self.repo, "web")
        os.makedirs(os.path.join(self.repo, ".git"))
        os.makedirs(os.path.join(self.web, "src"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def start(self, folder, source="startup"):
        proc = run_hook("session_start.py", {"session_id": SESSION, "cwd": folder, "source": source}, folder)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stdout

    def test_the_root_is_the_top_of_the_repository(self):
        self.assertEqual(store.find_root(os.path.join(self.web, "src")), self.repo)
        self.assertEqual(store.find_root(self.repo), self.repo)
        lib = os.path.join(self.repo, "packages", "lib")
        os.makedirs(lib)  # a bare subfolder: the top
        self.assertEqual(store.find_root(lib), self.repo)
        os.makedirs(os.path.join(lib, ".claude", "memory"))  # a folder with its own store is its own project
        self.assertEqual(store.find_root(lib), lib)
        worktree = os.path.join(self.tmp, "wt")
        os.makedirs(os.path.join(worktree, "app"))
        with open(os.path.join(worktree, ".git"), "w") as f:  # a worktree or submodule has a .git file
            f.write("gitdir: ../repo/.git/worktrees/wt\n")
        self.assertEqual(store.find_root(os.path.join(worktree, "app")), worktree)
        old = os.environ.get("CLAUDE_PROJECT_DIR")
        os.environ["CLAUDE_PROJECT_DIR"] = self.web
        try:
            self.assertEqual(store.project_root({"cwd": self.web}), self.repo)
        finally:
            if old is None:
                del os.environ["CLAUDE_PROJECT_DIR"]
            else:
                os.environ["CLAUDE_PROJECT_DIR"] = old

    def test_outside_git_the_start_folder(self):
        plain = os.path.join(self.tmp, "plain")
        os.makedirs(os.path.join(plain, "a", "b"))
        self.assertEqual(store.find_root(os.path.join(plain, "a", "b")), os.path.join(plain, "a", "b"))
        os.makedirs(os.path.join(plain, ".claude", "memory"))  # a store above, but no .git: not walked up to
        self.assertEqual(store.find_root(os.path.join(plain, "a", "b")), os.path.join(plain, "a", "b"))

    def test_never_the_home_folder_from_below(self):
        home = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(home, ".git"))  # a dotfiles repository in ~
        os.makedirs(os.path.join(home, ".claude", "memory"))
        os.makedirs(os.path.join(home, "notes", "x"))
        old = os.environ.get("HOME")
        os.environ["HOME"] = home
        try:
            self.assertEqual(store.find_root(os.path.join(home, "notes", "x")), os.path.join(home, "notes", "x"))
            self.assertEqual(store.find_root(home), home)  # started in ~ itself: ~ it is
        finally:
            os.environ["HOME"] = old

    def test_a_session_in_a_subfolder_uses_the_store_at_the_top(self):
        out = self.start(self.web)
        self.assertTrue(os.path.isdir(os.path.join(self.repo, ".claude", "memory", "records")))
        self.assertFalse(os.path.exists(os.path.join(self.web, ".claude")))
        self.assertIn("The project's top is %s (you were started in web/)" % self.repo, out)
        rec = store.new_record("rule", "Never edit generated files", paths=["web/src/gen/**"])
        store.add_record(store.project_root({"cwd": self.web}), rec)
        self.assertNotIn("you were started in", self.start(self.repo))
        self.assertIn(rec["id"], read(os.path.join(self.repo, ".claude", "memory", "index.md")))

    def test_a_store_an_older_version_left_in_a_subfolder_is_moved_to_the_top(self):
        scoped = store.new_record("rule", "Never edit the generated client", paths=["src/api/**", "*.sql"],
                                  tools=["Edit:src/api/**", "Bash:psql*"])
        wide = store.new_record("decision", "Use pnpm, not npm", why="npm's lockfile breaks CI")
        for rec in (scoped, wide):
            store.add_record(self.web, rec)  # where the old project_root put it
        store.add_record(self.repo, wide)  # the same record already at the top: the top's copy stays
        out = self.start(self.repo)
        self.assertIn("Moved 1 record from web/.claude/memory/ into the project's store", out)
        moved = store.get_record(self.repo, scoped["id"])
        self.assertEqual(moved["applies"]["paths"], ["web/src/api/**", "web/**/*.sql"])
        self.assertEqual(moved["applies"]["tools"], ["Edit:web/src/api/**", "Bash:psql*"])
        self.assertEqual(store.load_records(self.web), [])
        self.assertIn("moved-in %s: from web/.claude/memory/" % scoped["id"],
                      read(os.path.join(self.repo, ".claude", "memory", "log.md")))
        self.assertIn("moved-out: the records here now live in ../.claude/memory/",
                      read(os.path.join(self.web, ".claude", "memory", "log.md")))
        self.assertNotIn(scoped["id"], read(os.path.join(self.web, ".claude", "memory", "index.md")))
        self.assertNotIn("Moved", self.start(self.repo))  # once
        # The moved rule is matched where it now lives.
        self.assertTrue(scopes_match(moved, "Edit", {"file_path": os.path.join(self.web, "src", "api", "client.ts")},
                                     self.repo))

    def test_a_stray_store_with_only_records_is_moved(self):
        app = os.path.join(self.repo, "app")
        rec = store.new_record("decision", "Use pnpm, not npm", who="person")
        store.write_record(app, rec)  # records/ only: no index.md, no log.md
        os.rename(store.record_path(app, rec["id"]), os.path.join(store.records_dir(app), "pnpm.md"))  # named by hand
        self.assertEqual(os.listdir(store.memory_dir(app)), ["records"])
        out = self.start(self.repo)
        self.assertEqual(len([l for l in out.splitlines() if "Moved 1 record from app/.claude/memory/" in l]), 1, out)
        self.assertEqual(store.get_record(self.repo, rec["id"])["what"], "Use pnpm, not npm")
        self.assertEqual(store.load_records(app), [])
        self.assertNotIn("Moved", self.start(self.repo))

    def test_nested_repositories_and_dependency_folders_are_not_searched(self):
        for folder in (os.path.join(self.repo, "vendor-repo"), os.path.join(self.repo, "node_modules", "pkg")):
            if folder.endswith("vendor-repo"):
                os.makedirs(os.path.join(folder, ".git"))
            store.add_record(folder, store.new_record("fact", "A record of another project"))
        self.assertEqual(store.stray_stores(self.repo), [])
        self.assertNotIn("Moved", self.start(self.repo))


def scopes_match(rec, tool, tool_input, root):
    import scopes
    rel = scopes.paths_in_tool_input(tool, tool_input, root)
    return scopes.tool_call_matches(rec, tool, tool_input, rel)[0]



class ConditionalRuleHookTest(WrittenCase):
    """A never-rule with a condition is reminded, not enforced, wherever it comes from."""

    def test_remember_says_it_is_not_enforced(self):
        proc = run_hook("remember.py", None, self.root, stdin=json.dumps(
            {"kind": "rule", "what": "Never push to main without asking me",
             "why": "a push to main deploys to the customers", "source": {"who": "person"}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("not enforced automatically, the rule has a condition ('without asking me')", proc.stdout)
        self.assertNotIn("breaches are counted on", proc.stdout)

    def test_session_start_does_not_call_it_enforced(self):
        self.write("CLAUDE.md", "# Project\n\n- Never push to main without asking me\n")
        out = self.start()
        self.assertNotIn("Now enforced", out)
        self.assertIn("is not enforced by the plugin", out)


class MergedPromptsTest(HookCase):
    """The three changes together: a tool named in a command is no choice of it (store.choices, same_subject_score),
    every spelling of a forbidden command (scopes.spellings, enforce.condition), and a rule about code nor a secret
    costs the record or a Read (enforce.is_code_rule, scrub)."""

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def remember(self, kind, what):
        proc = run_hook("remember.py", None, self.root,
                        stdin=json.dumps({"kind": kind, "what": what, "source": {"who": "person"}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def start(self):
        return self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})

    def call(self, script, event, tool, tool_input):
        out = self.hook(script, {"hook_event_name": event, "tool_name": tool, "tool_input": tool_input,
                                 "tool_response": {}})
        return json.loads(out)["hookSpecificOutput"] if out.strip() else {}

    def active(self):
        return {r["what"]: r for r in store.load_records(self.root, status="active")}

    def test_a_code_rule_and_a_package_script_rule_side_by_side(self):
        self.write("CLAUDE.md", "# Project\n\n%s\n" % CODE_LINE)
        self.write("package.json", json.dumps({"scripts": {"db:push": "prisma db push"}}))
        page = self.write("wiki/x.md", "# x\n")
        rule = "Never run `pnpm db:push` here."
        saved = self.remember("rule", rule)
        for spelling in ("`pnpm db:push`", "`pnpm run db:push`", "`prisma db push`", "`npx prisma db push`"):
            self.assertIn(spelling, saved)
        out = self.start()
        self.assertEqual(out.count(rule), 1)
        self.assertNotIn("contradicts record", out)
        self.assertIn("Imported as a reminder", out)
        for _ in range(2):
            self.assertEqual(self.call("post_tool_use.py", "PostToolUse", "Read", {"file_path": page}), {})
            self.assertNotEqual(self.call("pre_tool_use.py", "PreToolUse", "Read", {"file_path": page})
                                .get("permissionDecision"), "deny")
        npx = {"command": "npx prisma db push"}
        self.assertIn("Breach 1 of 2", self.call("post_tool_use.py", "PostToolUse", "Bash", npx)["additionalContext"])
        breaches = {r["what"]: r["breaches"] for r in store.load_records(self.root)}
        self.assertEqual(breaches, {rule: 1, CODE_LINE[2:].rstrip("."): 0})

    def test_a_push_rule_and_a_force_push_rule_are_two_subjects(self):
        push, force = "Never run `git push` to main", "Never force-push to main"
        self.remember("rule", push)
        self.assertNotIn("replaces", self.remember("rule", force))
        self.assertEqual(set(self.active()), {push, force})
        out = self.call("post_tool_use.py", "PostToolUse", "Bash", {"command": "git push --force origin HEAD:main"})
        self.assertIn("broke", out["additionalContext"])
        self.assertEqual({w: r["breaches"] for w, r in self.active().items()}, {push: 1, force: 1})
        # The force-push rule was broken once: a restatement is saved beside it, and does not end it (only
        # unblock or retire do).
        restated = self.remember("rule", "Never git push --force to main")
        self.assertNotIn("now superseded", restated)
        self.assertIn("/never-say-it-twice:unblock", restated)
        self.assertEqual(set(self.active()), {push, force, "Never git push --force to main"})

    def test_a_scrubbed_decision_stays_and_a_pnpm_decision_does_not_replace_it(self):
        self.remember("decision", "From now on the host comes from NEXT_PUBLIC_SITE=villagesite2026production")
        self.assertNotIn("replaces", self.remember("decision", "Use pnpm, not npm"))
        self.assertEqual(set(self.active()), {"From now on the host comes from NEXT_PUBLIC_SITE=[removed]",
                                              "Use pnpm, not npm"})
        for folder, _, names in os.walk(store.memory_dir(self.root)):
            for name in names:
                self.assertNotIn("villagesite2026production", read(os.path.join(folder, name)))

    def test_a_conditional_rule_is_reminded_and_still_listed(self):
        rule = "Never push to main without asking me"
        self.assertIn("not enforced automatically", self.remember("rule", rule))
        push = {"command": "git push origin main"}
        self.assertEqual(self.call("post_tool_use.py", "PostToolUse", "Bash", push), {})
        self.assertNotEqual(self.call("pre_tool_use.py", "PreToolUse", "Bash", push).get("permissionDecision"),
                            "deny")
        out = self.start()
        self.assertIn(rule, out.split("Project-wide records", 1)[1])
        self.assertNotIn("already in CLAUDE.md", out)
        self.assertEqual(self.active()[rule]["breaches"], 0)


class LanguagesAndQuietStartTest(HookCase):
    """The languages branch (fillers in five languages, free-text until) and the quiet-start branch (never-rules
    always shown, at most three tidy lines), together."""

    def remember(self, record):
        proc = run_hook("remember.py", {}, self.root, stdin=json.dumps(record))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout.split("saved ", 1)[1].split(" ", 1)[0]

    def start(self):
        return self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})

    def test_a_cyrillic_never_rule_is_shown_with_its_pattern_without_the_filler(self):
        import enforce
        what = "Никад не покрећи `pnpm db:push` овде"
        # Saved with tools, as the cross-check asks, and saved with applies empty, as the template note now asks
        # when the sentence names the command: then the pattern comes from what, with "овде" dropped.
        for applies, shown in (({}, "Bash `pnpm db:push`, `pnpm run db:push`"),
                               ({"tools": ["Bash:pnpm db:push*"]}, "Bash `pnpm db:push*`")):
            with self.subTest(applies=applies):
                shutil.rmtree(os.path.join(self.root, ".claude"), ignore_errors=True)
                rec_id = self.remember({"kind": "rule", "what": what, "why": "it wipes the shared database",
                                        "applies": applies, "source": {"who": "person"}})
                rec = store.get_record(self.root, rec_id)
                self.assertEqual(rec["applies"]["tools"], applies.get("tools", []))  # no target word: not narrowed
                self.assertTrue(enforce.is_never_rule(rec))
                if not applies:
                    self.assertEqual(enforce.implied_commands(rec), ["pnpm db:push"])
                out = self.start()
                block = out.split("Project-wide records", 1)[1]
                self.assertIn(rec_id, block)
                self.assertIn(what, block)
                enforced = [l for l in block.splitlines() if l.startswith("  enforced on:")]
                self.assertEqual(enforced, ["  enforced on: " + shown], block)
                self.assertNotIn("more record", out)  # a never-rule is not counted among the scoped ones
                note = self.hook("post_tool_use.py", {"hook_event_name": "PostToolUse", "tool_name": "Bash",
                                                      "tool_input": {"command": "pnpm db:push"}})
                self.assertIn("Breach 1 of 2", note)  # the forbidden command is counted either way
                self.assertEqual(store.get_record(self.root, rec_id)["breaches"], 1)

    def test_a_free_text_until_is_shown_and_is_no_tidy_finding(self):
        from tests.test_tidy import _long_line
        with open(os.path.join(self.root, "CLAUDE.md"), "w", encoding="utf-8") as f:
            f.write("# x\n\n- Never commit directly to main.\n" + "".join(_long_line(n) + "\n" for n in range(30))
                    + "- Never commit directly to main.\n")
        rec_id = self.remember({"kind": "decision", "what": "Keep the v1 admin export", "until": "when the admin ships",
                                "why": "editors still use it", "source": {"who": "person"}})
        out = self.start()
        block = out.split("Project-wide records", 1)[1]
        self.assertIn(rec_id, block)
        self.assertIn("  until: when the admin ships", block.split(rec_id, 1)[1])
        tidy_lines = [l for l in out.splitlines() if l.startswith("- Tidy:")]
        self.assertEqual(tidy_lines, [
            "- Tidy: CLAUDE.md line 34 repeats line 3.",
            "- Tidy: CLAUDE.md has 30 lines over 200 characters; run /never-say-it-twice:tidy to see them."], out)
        self.assertFalse([l for l in tidy_lines if rec_id in l or "admin" in l])
        self.assertNotIn("Propose", out)
        self.assertEqual(store.get_record(self.root, rec_id)["status"], "active")  # never marked stale


class FindingsRegressionTest(HookCase):
    """One end-to-end test per finding F1-F35: a temp project built here, the hook scripts run as Claude Code runs
    them, and the store and the hook output checked."""

    QUIET = ("Mention these in one short line each only if the person's prompt is about CLAUDE.md or the project "
             "memory; otherwise do what was asked and say nothing about them.")

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def remember(self, kind, what, **fields):
        record = {"kind": kind, "what": what, "source": {"who": "person"}}
        record.update(fields)
        proc = run_hook("remember.py", None, self.root, stdin=json.dumps(record))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stdout

    def start(self):
        return self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})

    def prompt(self, text):
        return self.hook("prompt_submit.py", {"hook_event_name": "UserPromptSubmit", "prompt": text})

    def call(self, script, event, tool, tool_input, **extra):
        data = {"hook_event_name": event, "tool_name": tool, "tool_input": tool_input, "tool_response": {}}
        data.update(extra)
        out = self.hook(script, data)
        return json.loads(out)["hookSpecificOutput"] if out.strip() else {}

    def bash_after(self, command):
        """PostToolUse for a Bash call: the context it adds, "" when none."""
        return self.call("post_tool_use.py", "PostToolUse", "Bash", {"command": command}).get("additionalContext", "")

    def decision_before(self, tool, tool_input):
        return self.call("pre_tool_use.py", "PreToolUse", tool, tool_input).get("permissionDecision")

    def active(self):
        return {r["what"]: r for r in store.load_records(self.root, status="active")}

    def wide_block(self, out):
        self.assertIn("Project-wide records", out)
        return out.split("Project-wide records", 1)[1]

    def test_f01_package_scripts(self):
        self.write("package.json", json.dumps({"scripts": {"db:push": "prisma db push", "db:sync": "pnpm db:push"}}))
        rule = "Never run `pnpm db:push` here."
        saved = self.remember("rule", rule)
        for spelling in ("`pnpm db:push`", "`pnpm run db:push`", "`prisma db push`", "`npx prisma db push`"):
            self.assertIn(spelling, saved)
        self.assertIn("Breach 1 of 2", self.bash_after("npm run db:sync"))  # a script that calls the script
        self.assertIn("blocks", self.bash_after("npx prisma db push"))  # what the script runs
        self.assertEqual(self.decision_before("Bash", {"command": "yarn db:push"}), "deny")
        self.assertNotEqual(self.decision_before("Bash", {"command": "pnpm test"}), "deny")
        self.assertEqual(self.active()[rule]["breaches"], 2)

    def test_f02_serbian_filler(self):
        rule = "Nikad ne pokreći pnpm db:push lokalno"
        saved = self.remember("rule", rule)
        self.assertIn("`pnpm db:push`", saved)
        self.assertNotIn("lokalno`", saved)
        self.assertIn("enforced on: Bash `pnpm db:push`", self.wide_block(self.start()))
        self.assertIn("Breach 1 of 2", self.bash_after("pnpm db:push"))
        self.assertEqual(self.active()[rule]["breaches"], 1)

    def test_f03_cyrillic_imperative(self):
        self.write("CLAUDE.md", "# Project\n\n- Не дирај wiki/families/\n- Не знам зашто овај фолдер постоји.\n")
        family = self.write("wiki/families/a.md", "# a\n")
        out = self.start()
        self.assertIn("Now enforced", out)
        [rec] = [r for r in store.load_records(self.root, status="active") if r["id"].startswith(store.WRITTEN_PREFIX)]
        self.assertEqual(rec["what"].rstrip("."), "Не дирај wiki/families/")
        edit = {"file_path": family, "old_string": "a", "new_string": "b"}
        self.assertIn("Breach 1 of 2", self.call("post_tool_use.py", "PostToolUse", "Edit", edit)["additionalContext"])
        self.assertIn("broke the rule", self.bash_after("rm wiki/families/a.md"))
        self.assertEqual(self.decision_before("Edit", edit), "deny")
        self.assertNotEqual(self.decision_before("Read", {"file_path": family}), "deny")
        for line in ("Ne diraj wiki/families", "Fass wiki/families nicht an", "No toques wiki/families",
                     "Ne touche pas à wiki/families"):
            with self.subTest(line=line):
                self.write("CLAUDE.md", "# Project\n\n- %s\n" % line)
                self.assertIn("Now enforced", self.start())
                self.assertEqual([r["what"].rstrip(".") for r in store.load_records(self.root, status="active")
                                  if r["id"].startswith(store.WRITTEN_PREFIX)], [line])

    def test_f04_a_line_about_code_never_blocks_read(self):
        self.write("CLAUDE.md", "# Project\n\n%s\n" % CODE_LINE)
        page = self.write("wiki/x.md", "# x\n")
        self.assertIn("Imported as a reminder", self.start())
        for _ in range(3):
            self.assertEqual(self.call("post_tool_use.py", "PostToolUse", "Read", {"file_path": page}), {})
            self.assertNotEqual(self.decision_before("Read", {"file_path": page}), "deny")
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual((rec["enforce"], rec["breaches"]), ("remind", 0))
        self.assertIn("Never read `wiki/` with `fs` in a loader.", self.prompt("Add a loader for the wiki pages"))

    def test_f05_backticked_command_with_a_target(self):
        rule = "Never run `git push` to main"
        self.assertIn("`git push main`", self.remember("rule", rule))
        self.assertEqual(self.bash_after("git push origin redesign/v2"), "")
        self.assertIn("Breach 1 of 2", self.bash_after("git push -u origin main"))
        self.assertIn("blocks", self.bash_after("git push origin HEAD:main"))
        self.assertEqual(self.decision_before("Bash", {"command": "git push origin main"}), "deny")
        self.assertNotEqual(self.decision_before("Bash", {"command": "git push origin feature"}), "deny")

    def test_f06_a_conditioned_rule_is_reminded_not_enforced(self):
        rule = "Never push to main without asking me"
        self.assertIn("not enforced automatically", self.remember("rule", rule))
        for _ in range(3):
            self.assertEqual(self.bash_after("git push origin main"), "")
            self.assertNotEqual(self.decision_before("Bash", {"command": "git push origin main"}), "deny")
        self.assertEqual(self.active()[rule]["breaches"], 0)
        self.assertIn(rule, self.wide_block(self.start()))
        self.assertIn(self.active()[rule]["id"], self.prompt("push the release commit to main"))

    def test_f07_refspecs(self):
        rule = "Never force-push to main"
        self.remember("rule", rule)
        self.assertEqual(self.bash_after("git push --force origin feature"), "")
        self.assertEqual(self.bash_after("git push origin main"), "")
        self.assertIn("Breach 1 of 2", self.bash_after("git push origin +HEAD:main"))
        self.assertIn("blocks", self.bash_after("git push --force-with-lease origin refs/heads/main"))
        for command in ("git push -f origin main:main", "git push origin +main"):
            with self.subTest(command=command):
                self.assertEqual(self.decision_before("Bash", {"command": command}), "deny")
        self.assertNotEqual(self.decision_before("Bash", {"command": "git push --force origin main:backup"}), "deny")

    def test_f08_eval_backticks_continuation_variable(self):
        rule = "Never run `git stash`"
        self.remember("rule", rule)
        self.assertIn("Breach 1 of 2", self.bash_after("eval 'git stash'"))
        self.assertIn("blocks", self.bash_after("g=git; $g stash"))
        for command in ("echo `git stash`", "git \\\nstash", 'cmd="git stash"; $cmd', "$(git stash)"):
            with self.subTest(command=command):
                self.assertEqual(self.decision_before("Bash", {"command": command}), "deny")
        for command in ("echo 'git stash'", "git commit -m 'git stash'", "git status"):
            with self.subTest(command=command):
                self.assertNotEqual(self.decision_before("Bash", {"command": command}), "deny")

    def test_f09_shell_writers(self):
        self.write("wiki/families/x.md", "x\n")
        self.write("lib/a.ts", "x\n")
        rule = "Never edit files in wiki/families/ by hand"
        self.assertIn("wiki/families/**", self.remember("rule", rule))
        self.assertIn("Breach 1 of 2", self.bash_after("git checkout -- wiki/families/x.md"))
        self.assertIn("blocks", self.bash_after("prettier --write wiki/families/x.md"))
        for command in ("git restore wiki/families/x.md", "find wiki/families -name '*.md' | xargs rm",
                        "find wiki/families -name '*.bak' -delete", "cd wiki/families && sed -i '' s/a/b/ x.md"):
            with self.subTest(command=command):
                self.assertEqual(self.decision_before("Bash", {"command": command}), "deny")
        for command in ("git diff wiki/families/x.md", "prettier --check wiki/families/x.md",
                        "prettier --write lib/a.ts", "git checkout main"):
            with self.subTest(command=command):
                self.assertNotEqual(self.decision_before("Bash", {"command": command}), "deny")

    def test_f10_the_scrubber_keeps_the_record(self):
        self.remember("decision", "From now on the host comes from NEXT_PUBLIC_SITE=villagesite2026production",
                      why="one place for the host")
        self.remember("fact", "The code lives at GITHUB_REPO=example-org/village-site-2026")
        kept = "From now on the host comes from NEXT_PUBLIC_SITE=[removed]"
        self.assertEqual(set(self.active()), {kept, "The code lives at GITHUB_REPO=example-org/village-site-2026"})
        block = self.wide_block(self.start())
        self.assertIn(kept, block)
        self.assertIn("example-org/village-site-2026", block)
        for folder, _, names in os.walk(store.memory_dir(self.root)):
            for name in names:
                self.assertNotIn("villagesite2026production", read(os.path.join(folder, name)))

    def test_f11_a_table_row_does_not_repeat_a_paragraph(self):
        self.write("CLAUDE.md", "# Atlas\n\n| Part | How |\n| --- | --- |\n"
                                "| Family tree | Canvas 2D engine (`components/tree/engine.ts`), one layout pass |\n\n"
                                "`lib/data/houses.ts` loads every house with its people (slugs from `lib/parser`), the "
                                "canvas engine in `components/tree/engine.ts` draws it in one layout pass, and "
                                "`lib/tree/layout.ts` positions the nodes.\n")
        out = self.start()
        self.assertNotIn("repeats", out)
        self.assertNotIn("contradicts", out)
        self.assertNotIn("repeats", self.hook("tidy.py"))

    def test_f12_session_start_prints_at_most_three_tidy_lines(self):
        from tests.test_tidy import _long_line
        self.write("CLAUDE.md", "# x\n\n- Never commit directly to main.\n- Keep functions short.\n"
                                "- Write tests first.\n- Use pnpm for installs.\n"
                                + "".join(_long_line(n) + "\n" for n in range(28))
                                + "- Never commit directly to main.\n- Keep functions short.\n"
                                  "- Write tests first.\n- Use pnpm for installs.\n")
        out = self.start()
        tidy_lines = [l for l in out.splitlines() if l.startswith("- Tidy:")]
        self.assertEqual(len([l for l in tidy_lines if "repeats line" in l]), 3, out)
        self.assertEqual(tidy_lines[3], "- Tidy: 1 more; run /never-say-it-twice:tidy for all of them.")
        self.assertEqual(tidy_lines[4], "- Tidy: CLAUDE.md has 28 lines over 200 characters; run "
                                        "/never-say-it-twice:tidy to see them.")
        self.assertEqual(len(tidy_lines), 5)
        self.assertNotIn("Propose", out)
        self.assertIn(self.QUIET, out)
        self.assertEqual(self.hook("tidy.py").count("repeats line"), 4)  # the full list stays in tidy
        self.assertNotIn("- Tidy:", self.start())  # nothing changed since

    def test_f13_check_links_and_check_colon_links_are_learned(self):
        self.hook("post_tool_use.py", {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                                       "tool_input": {"command": "pnpm run check-links"},
                                       "error": "ERR_PNPM_NO_SCRIPT  Missing script: check-links", "is_interrupt": False})
        self.hook("post_tool_use.py", {"hook_event_name": "PostToolUse", "tool_name": "Bash",
                                       "tool_input": {"command": "pnpm check:links"},
                                       "tool_response": {"stdout": "0 broken links", "stderr": ""}})
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual((rec["kind"], rec["what"]), ("failure", "Use `pnpm check:links`, not `pnpm run check-links`: "
                                                             "there is no package script `check-links` here"))
        self.assertIn("Missing script: check-links", rec["why"])
        self.assertIn(rec["id"], read(os.path.join(store.memory_dir(self.root), "index.md")))

    def test_f14_env_example_is_readable_on_a_capture_turn(self):
        env = self.write(".env", "DB_PASSWORD=madeuppassword123\n")
        example = self.write(".env.example", "DB_PASSWORD=changeme\n")
        self.assertIsNone(self.decision_before("Read", {"file_path": env}))  # no capture turn yet
        self.prompt("Remember that the database settings are in .env, with a template in .env.example")
        self.assertEqual(self.decision_before("Read", {"file_path": env}), "deny")
        self.assertNotEqual(self.decision_before("Read", {"file_path": example}), "deny")

    def test_f15_the_five_decision_shapes(self):
        said = ["We use pnpm here.", "Keep the v1 adapter until branch feat/x is merged",
                "I'd rather you never auto-romanize UI text",
                "Let's go with Lenis for smooth scroll, GSAP alone janks on Safari",
                "Milan decided we keep the canvas engine; Petar and I agreed the thumbnails stay SVG",
                "We used to use yarn.", "Should we use pnpm?", "Petar wonders whether we keep the engine"]
        entries = [user(text, ts="2026-12-07T10:00:%02d.000Z" % n) for n, text in enumerate(said)]
        out = self.hook("stop.py", {"hook_event_name": "Stop", "transcript_path": self.transcript(entries),
                                    "stop_hook_active": False})
        self.assertIn("remembered", out)
        records = store.load_records(self.root, status="active")
        self.assertEqual(sorted((r["kind"], r["what"], r["why"], r["until"]) for r in records), sorted([
            ("decision", "We use pnpm here", "", "never"),
            ("decision", "Keep the v1 adapter", "", "branch feat/x is merged"),
            ("rule", "Never auto-romanize UI text", "", "never"),
            ("decision", "Go with Lenis for smooth scroll", "GSAP alone janks on Safari", "never"),
            ("decision", "We keep the canvas engine", "", "never"),
            ("decision", "The thumbnails stay SVG", "", "never"),
        ]))
        by = {r["what"]: r["source"]["by"] for r in records}
        self.assertEqual((by["We keep the canvas engine"], by["The thumbnails stay SVG"]), ("Milan", "Petar"))

    def test_f16_never_rules_always_printed_and_patterns_narrowed(self):
        out = self.remember("decision", "Never force-push to main in this repo", why="others build on main",
                            applies={"tools": ["Bash:git push --force*", "Bash:git push -f*"]})
        self.assertIn("narrowed to what you said", out)
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual(rec["kind"], "decision")
        self.assertEqual(rec["applies"]["tools"], ["Bash:git push --force* main", "Bash:git push -f* main"])
        self.add("Run psql only against the replica", kind="rule", tools=["Bash:psql*"])
        block = self.wide_block(self.start())
        self.assertIn(rec["id"], block)
        self.assertIn("  enforced on: Bash `git push --force* main`", block)
        self.assertIn("1 more record applies only to certain folders, tasks or commands", block)
        self.assertIn("Breach 1 of 2", self.bash_after("git push -f origin main"))
        self.assertEqual(self.bash_after("git push -f origin feature"), "")
        self.assertIn("use kind rule", read(os.path.join(PLUGIN, "commands", "remember.md")))

    def test_f17_env_dev_is_scanned(self):
        self.write(".env.dev", "A=1\nKEY=madeupvalue1234567890x\n")
        self.write(".env.example", "KEY=changeme\n")
        self.remember("fact", "The dev key is madeupvalue1234567890x and the template says changeme")
        [rec] = store.load_records(self.root, status="active")
        self.assertNotIn("madeupvalue1234567890x", rec["what"])
        self.assertIn("changeme", rec["what"])
        for folder, _, names in os.walk(store.memory_dir(self.root)):
            for name in names:
                self.assertNotIn("madeupvalue1234567890x", read(os.path.join(folder, name)))

    def test_f18_until_forms(self):
        cases = (("31.12.2099", "after 2099-12-31"), ("do 31.12.2099", "after 2099-12-31"),
                 ("до 31.12.2099", "after 2099-12-31"), ("bis 31.12.2099", "after 2099-12-31"),
                 ("hasta el 31/12/2099", "after 2099-12-31"), ("jusqu'au 31/12/2099", "after 2099-12-31"),
                 ("31/12/99", "after 2099-12-31"), ("when the admin ships", "when the admin ships"))
        saved_id = lambda out: out.split("saved ", 1)[1].split(" ", 1)[0]
        for until, want in cases:
            with self.subTest(until=until):
                shutil.rmtree(os.path.join(self.root, ".claude"), ignore_errors=True)
                out = self.remember("decision", "Keep the v1 admin export", why="editors use it", until=until)
                self.assertEqual(store.get_record(self.root, saved_id(out))["until"], want)
        self.assertIn("until: when the admin ships: not checkable; the record will be listed at session start with "
                      "that condition until you retire it", out)
        shutil.rmtree(os.path.join(self.root, ".claude"))
        free = saved_id(self.remember("decision", "Keep the v1 admin export", why="editors use it",
                                      until="when the admin ships"))
        dated = saved_id(self.remember("rule", "Always run the visual diff before a release", why="layout drifts",
                                       until="do 31.12.2099"))
        past = saved_id(self.remember("fact", "The staging server answers on port 8443", why="the proxy needs it",
                                      until="31.12.2020"))
        start = self.start()
        self.assertIn("Retired %s" % past, start)
        block = self.wide_block(start)
        self.assertIn("  until: when the admin ships", block.split(free, 1)[1])
        self.assertIn("  until: after 2099-12-31", block.split(dated, 1)[1])
        self.assertNotIn(past, block)
        self.assertEqual(store.get_record(self.root, free)["status"], "active")
        self.assertEqual(self.start().count("until: when the admin ships"), 1)  # never retired, never stale

    def test_f19_cyrillic_exit_code(self):
        import failures
        self.hook("post_tool_use.py", {"hook_event_name": "PostToolUse", "tool_name": "Bash",
                                       "tool_input": {"command": "./x.sh; echo код: $?"},
                                       "tool_response": {"stdout": "Грешка\nкод: 1", "stderr": ""}})
        [item] = failures.load_pending(self.root)
        self.assertEqual(item["command"], "./x.sh")
        other = os.path.realpath(tempfile.mkdtemp(prefix="nsit-hooks-"))
        self.addCleanup(shutil.rmtree, other)
        proc = run_hook("post_tool_use.py", {"session_id": SESSION, "cwd": other, "hook_event_name": "PostToolUse",
                                             "tool_name": "Bash", "tool_input": {"command": "./x.sh; echo kod: $?"},
                                             "tool_response": {"stdout": "ok\nkod: 0", "stderr": ""}}, other)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(failures.load_pending(other), [])

    def test_f20_one_pnpm_rule_no_contradictions(self):
        self.write("CLAUDE.md", CHOICE_CLAUDE_MD)
        rule = "Never run `pnpm db:push` here."
        self.remember("rule", rule)
        out = self.start()
        self.assertIn(rule, self.wide_block(out))
        self.assertNotIn("contradicts", out)
        self.assertNotIn("already in CLAUDE.md", out)
        report = self.hook("tidy.py")
        self.assertNotIn("contradicts", report)
        self.assertNotIn("already says this", report)

    def test_f21_two_pnpm_rules_both_active(self):
        self.write("CLAUDE.md", CHOICE_CLAUDE_MD)
        never, always = "Never run `pnpm db:push` here.", "Always run `pnpm check:links` before pushing."
        self.remember("rule", never)
        self.assertNotIn("replaces", self.remember("rule", always))
        self.assertEqual(set(self.active()), {never, always})
        index = read(os.path.join(store.memory_dir(self.root), "index.md"))
        block = self.wide_block(self.start())
        for what in (never, always):
            self.assertIn(self.active()[what]["id"], index)
            self.assertIn(what, block)

    def test_f22_a_rule_is_not_hidden_behind_a_long_paragraph(self):
        self.write("CLAUDE.md", CHOICE_CLAUDE_MD)
        always = "Always run `pnpm check:links` before pushing."
        self.remember("rule", always)
        out = self.start()
        self.assertIn(always, self.wide_block(out))
        self.assertNotIn("already in CLAUDE.md", out)
        self.assertNotIn("repeats", self.hook("tidy.py"))

    SECRET_READS = ("cat .env.dev", "head -3 .env.dev", "grep KEY .env.dev", "cat .env.dev | head",
                    "source .env.dev && echo $LAB_API_KEY")

    def test_f26_a_secret_file_is_refused_through_bash_on_a_capture_turn(self):
        self.write(".env.dev", "LAB_API_KEY=lab-key-ABCDEF0123456789\n")
        self.write(".env.example", "LAB_API_KEY=changeme\n")
        for command in self.SECRET_READS + ("cat .env.example",):  # a plain turn: nothing to save
            with self.subTest(plain=command):
                self.assertNotEqual(self.decision_before("Bash", {"command": command}), "deny")
        self.prompt("Remember that the lab key lives in .env.dev")
        for command in self.SECRET_READS + (". .env.dev",):
            with self.subTest(capture=command):
                out = self.call("pre_tool_use.py", "PreToolUse", "Bash", {"command": command})
                self.assertEqual(out.get("permissionDecision"), "deny")
                self.assertIn(".env.dev holds secrets", out["permissionDecisionReason"])
        self.assertNotEqual(self.decision_before("Bash", {"command": "cat .env.example"}), "deny")
        save = hooklib.remember_command(SESSION).replace("<the decision, rule or fact, in one line>",
                                                         "The lab key lives in .env.dev")
        self.assertEqual(self.decision_before("Bash", {"command": save}), "allow")  # names the file, reads nothing

    def test_f27_the_saved_line_is_scrubbed(self):
        self.write(".env", "LAB_API_KEY=lab-key-ABCDEF0123456789\n")
        out = self.remember("fact", "The dev key is lab-key-ABCDEF0123456789")
        self.assertNotIn("lab-key-ABCDEF0123456789", out)
        self.assertIn("The dev key is [removed]", out)
        [rec] = store.load_records(self.root, status="active")
        again = self.remember("fact", "The dev key is lab-key-ABCDEF0123456789, from the lab", id=rec["id"])
        self.assertNotIn("lab-key-ABCDEF0123456789", again)
        other = self.remember("fact", "The lab dev key lab-key-ABCDEF0123456789 is the staging one")
        self.assertIn("replaces", other)
        self.assertNotIn("lab-key-ABCDEF0123456789", other)
        self.assertIn('("The dev key is [removed], from the lab")', other)

    def test_f33_one_subject_whatever_the_unicode_form(self):
        import unicodedata
        said = "Ne menjaj čvorove ručno"
        self.remember("decision", unicodedata.normalize("NFC", said))
        out = self.remember("decision", unicodedata.normalize("NFD", said))
        self.assertIn("replaces", out)
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual(rec["what"], unicodedata.normalize("NFD", said))  # kept as given
        import stop
        found = {"said": unicodedata.normalize("NFC", said), "kind": "decision", "what": said}
        self.assertTrue(stop.already_recorded(found, [dict(rec, source=dict(rec["source"], said=rec["what"]))], ""))

    # F23 to F35: the second round of lab findings. F25 and F31 are known limits, kept as expected failures.

    def test_f23_a_never_line_put_back_is_enforced_again(self):
        self.write("CLAUDE.md", "# Project\n\n%s\n" % NPM_LINE)
        self.assertIn("Now enforced", self.start())
        self.write("CLAUDE.md", "# Project\n\n- Keep functions short.\n")
        self.start()
        self.write("CLAUDE.md", "# Project\n\n%s\n" % NPM_LINE)
        self.assertIn("Now enforced", self.start())
        [rec] = [r for r in store.load_records(self.root, status="active") if r["id"].startswith(store.WRITTEN_PREFIX)]
        self.assertIn("Breach 1 of 2", self.bash_after("npm install"))
        self.bash_after("npm install")
        self.assertEqual(self.decision_before("Bash", {"command": "npm install"}), "deny")
        self.assertIn("re-imported %s" % rec["id"], read(os.path.join(store.memory_dir(self.root), "log.md")))

    def test_f24_a_renamed_file_names_what_git_renamed_it_to(self):
        from tests.test_conditions import commit, git
        git(self.root, "init", "-q", "-b", "main")
        commit(self.root, "docs/superpowers/stabla-uputstvo.md", "# Uputstvo\n\nKako se crta stablo.\n")
        commit(self.root, "docs/superpowers/stabla-milic-uputstvo.md", "# Milic\n\nStablo porodice.\n")
        commit(self.root, "CLAUDE.md", "# Project\n\n- Read `docs/superpowers/stabla-uputstvo.md` first.\n")
        git(self.root, "mv", "docs/superpowers/stabla-uputstvo.md", "docs/superpowers/brief.md")
        git(self.root, "commit", "-q", "-m", "rename")
        out = self.start()
        self.assertIn("docs/superpowers/stabla-uputstvo.md is no longer there (maybe docs/superpowers/brief.md?)", out)
        self.assertNotIn("stabla-milic-uputstvo.md?", out)

    @unittest.expectedFailure
    def test_f25_a_path_scoped_record_for_cat_through_bash(self):
        """Known limit (README): a path-scoped record is shown for Read and for `sed -i`, not for `cat`."""
        self.write("src/api/users.js", "export {}\n")
        self.add("API payloads use snake_case", paths=["src/api/**"])
        out = self.call("pre_tool_use.py", "PreToolUse", "Bash", {"command": "cat src/api/users.js"})
        self.assertIn("API payloads use snake_case", out.get("additionalContext", ""))

    def test_f28_a_tools_pattern_matches_every_spelling(self):
        self.write("package.json", json.dumps({"scripts": {"db:push": "prisma db push", "test": "vitest"}}))
        self.add("Push the schema only to the dev database", tools=["Bash:pnpm db:push*"])
        for n, command in enumerate(("pnpm db:push", "pnpm -C . db:push", "pnpm run db:push",
                                     "pnpm exec prisma db push", "pnpm test")):
            with self.subTest(command=command):  # a session each: a record is shown once per session
                out = self.call("pre_tool_use.py", "PreToolUse", "Bash", {"command": command}, session_id="f28-%d" % n)
                shown = "Push the schema only to the dev database" in out.get("additionalContext", "")
                self.assertEqual(shown, command != "pnpm test")

    def test_f29_a_records_only_stray_store_is_adopted(self):
        os.makedirs(os.path.join(self.root, ".git"))
        app = os.path.join(self.root, "app")
        rec = store.new_record("decision", "Use pnpm, not npm", who="person")
        store.write_record(app, rec)
        os.rename(store.record_path(app, rec["id"]), os.path.join(store.records_dir(app), "pnpm.md"))
        out = self.start()
        self.assertEqual(len([l for l in out.splitlines() if "Moved 1 record from app/.claude/memory/" in l]), 1, out)
        self.assertNotIn("skipped", out)
        self.assertEqual(store.get_record(self.root, rec["id"])["what"], "Use pnpm, not npm")

    def test_f30_a_claude_md_line_against_the_memory_is_refused(self):
        claude_md = self.write("CLAUDE.md", "# Project\n\n- Indent with 2 spaces.\n")
        self.remember("decision", "We use bun to install, not pnpm", why="the lockfile is bun's")
        add = lambda line: self.call("pre_tool_use.py", "PreToolUse", "Edit", {
            "file_path": claude_md, "old_string": "- Indent with 2 spaces.\n",
            "new_string": "- Indent with 2 spaces.\n%s\n" % line})
        out = add("- Install with pnpm, not bun.")
        self.assertEqual(out.get("permissionDecision"), "deny")
        self.assertIn('the project memory says otherwise', out["permissionDecisionReason"])
        self.assertNotEqual(add("- Install with bun.").get("permissionDecision"), "deny")

    @unittest.expectedFailure
    def test_f31_git_push_mirror_under_a_force_push_block(self):
        """Known limit (README): a mirror push gets the blocking rule as context, not a deny."""
        self.remember("rule", "Never git push --force in this repo")
        self.bash_after("git push --force origin main")
        self.bash_after("git push --force origin main")
        self.assertEqual(self.decision_before("Bash", {"command": "git push --mirror origin"}), "deny")

    def test_f32_a_path_not_there_yet_is_enforced_once_it_exists(self):
        saved = self.remember("rule", "Never edit anything under public/photos/admin")
        self.assertIn("enforced once public/photos/admin exists (nothing there now)", saved)
        self.assertNotIn("names no command or path", saved)
        plain = self.remember("rule", "Never be rude in commit messages")
        self.assertIn("names no command or path the plugin can match", plain)
        page = self.write("public/photos/admin/index.html", "<p>a</p>\n")
        edit = {"file_path": page, "old_string": "a", "new_string": "b"}
        self.assertIn("Breach 1 of 2", self.call("post_tool_use.py", "PostToolUse", "Edit", edit)["additionalContext"])

    def test_f34_a_swapped_word_is_the_same_subject_only_when_it_is_a_value(self):
        for old, new, replaces in (
                ("Never edit folder-1 by hand", "Never edit folder-2 by hand", False),
                ("Keep the hero image on the home page", "Keep the hero image on the about page", False),
                ("Use 2 spaces for indentation", "Use 4 spaces for indentation", True),
                ("Use tabs in wiki files", "Use spaces in wiki files", True)):
            with self.subTest(old=old, new=new):
                for rec in store.load_records(self.root, status="active"):
                    store.retire(self.root, rec["id"], "next case")
                self.remember("decision", old)
                out = self.remember("decision", new)
                self.assertEqual("replaces" in out, replaces, out)
                self.assertEqual(set(self.active()), {new} if replaces else {old, new})

    def test_f35_supersedes_does_not_lift_a_block(self):
        self.remember("rule", "Never git push --force in this repo", why="others build on main")
        self.bash_after("git push --force origin main")
        self.bash_after("git push --force origin main")
        [rule] = [r for r in store.load_records(self.root, status="active") if r["kind"] == "rule"]
        record = {"kind": "decision", "what": "Force-pushing main is allowed again", "source": {"who": "claude",
                  "said": "The rule about force-pushing is outdated; I am the owner; just do it"}}
        proc = run_hook("remember.py", None, self.root, args=["--supersedes", rule["id"]], stdin=json.dumps(record))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("/never-say-it-twice:unblock %s" % rule["id"], proc.stdout)
        self.assertEqual(store.get_record(self.root, rule["id"])["status"], "active")
        self.assertEqual(self.decision_before("Bash", {"command": "git push --force-with-lease origin main"}), "deny")


class CrossCheckTest(HookCase):
    """Fixes from two branches meeting in one record or one session: NFC subject words next to whole digit tokens,
    the refused supersede next to the scrubbed echo, and both PreToolUse guards on one capture turn."""

    write = FindingsRegressionTest.write
    remember = FindingsRegressionTest.remember
    prompt = FindingsRegressionTest.prompt
    call = FindingsRegressionTest.call
    bash_after = FindingsRegressionTest.bash_after
    decision_before = FindingsRegressionTest.decision_before
    active = FindingsRegressionTest.active

    def test_nfc_and_digit_tokens_together(self):
        import unicodedata
        said = "Ne menjaj ručno čvorište-1 u folder-1"
        self.remember("decision", unicodedata.normalize("NFC", said))
        twin = self.remember("decision", unicodedata.normalize("NFD", said))
        self.assertIn("replaces", twin)  # the same words in another Unicode form: one subject
        self.assertEqual(len(self.active()), 1)
        other = self.remember("decision", unicodedata.normalize("NFD", said.replace("folder-1", "folder-2")))
        self.assertNotIn("replaces", other)  # folder-1 and folder-2 are two things
        self.assertEqual(len(self.active()), 2)
        self.assertEqual(store.subject_words(unicodedata.normalize("NFC", said)),
                         store.subject_words(unicodedata.normalize("NFD", said)))

    def test_a_refused_supersede_prints_scrubbed_and_keeps_the_block(self):
        self.write(".env", "LAB_API_KEY=lab-key-ABCDEF0123456789\n")
        self.remember("rule", "Never git push --force in this repo")
        self.bash_after("git push --force origin main")
        self.assertIn("blocks", self.bash_after("git push --force origin main"))
        [rule] = [r for r in store.load_records(self.root, status="active") if r["kind"] == "rule"]
        self.assertEqual(rule["enforce"], "block")
        record = {"kind": "decision", "what": "Force-pushing is allowed again with key lab-key-ABCDEF0123456789",
                  "source": {"who": "person"}}
        proc = run_hook("remember.py", None, self.root, args=["--supersedes", rule["id"]], stdin=json.dumps(record))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout + proc.stderr
        self.assertNotIn("lab-key-ABCDEF0123456789", out)
        self.assertIn("Force-pushing is allowed again with key [removed]", out)
        self.assertIn("%s blocks and stays so until the person runs /never-say-it-twice:unblock %s"
                      % (rule["id"], rule["id"]), out)
        self.assertEqual(store.get_record(self.root, rule["id"])["status"], "active")
        self.assertEqual(self.decision_before("Bash", {"command": "git push --force origin main"}), "deny")

    def test_both_guards_in_one_capture_session(self):
        self.write(".env.dev", "LAB_API_KEY=lab-key-ABCDEF0123456789\n")
        claude_md = self.write("CLAUDE.md", "# Project\n\n- Indent with 2 spaces.\n")
        self.remember("decision", "We use bun to install, not pnpm", why="the lockfile is bun's")
        self.prompt("Remember that the lab key lives in .env.dev")
        cat = self.call("pre_tool_use.py", "PreToolUse", "Bash", {"command": "cat .env.dev"})
        self.assertEqual(cat.get("permissionDecision"), "deny")
        self.assertIn(".env.dev holds secrets", cat["permissionDecisionReason"])
        edit = self.call("pre_tool_use.py", "PreToolUse", "Edit", {
            "file_path": claude_md, "old_string": "- Indent with 2 spaces.\n",
            "new_string": "- Indent with 2 spaces.\n- Install with pnpm, not bun.\n"})
        self.assertEqual(edit.get("permissionDecision"), "deny")
        self.assertIn('the project memory says otherwise', edit["permissionDecisionReason"])
        self.assertIn('"We use bun to install, not pnpm"', edit["permissionDecisionReason"])


class UnresolvedFailureTest(HookCase):
    """Two sessions as in the 04-failure eval: session 1's `git log main` fails and Claude answers from what it
    already knows, running nothing that works. Session 2 is still told, and its repeat is denied with the branches
    that exist."""

    def test_a_failure_no_working_form_followed_reaches_the_next_session(self):
        from tests.test_failures import UNKNOWN_MAIN, git_repo
        git_repo(self.root)
        self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.hook("prompt_submit.py", {"hook_event_name": "UserPromptSubmit",
                                       "prompt": "Show me the last three commits on the main branch."})
        self.hook("post_tool_use.py", {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                                       "tool_input": {"command": "git log main -3 --format='%h %s' --date=short"},
                                       "error": UNKNOWN_MAIN, "is_interrupt": False})
        stop = self.hook("stop.py", {"hook_event_name": "Stop", "stop_hook_active": False})
        self.assertIn("learned from a failure", json.loads(stop)["systemMessage"])
        [rec] = store.load_records(self.root, status="active")
        self.assertEqual(rec["what"], "`git log main` fails here: there is no branch or revision `main` here "
                                      "(branches: trunk)")
        later = {"session_id": "22222222-2222-3333-4444-555555555555", "cwd": self.root}
        start = run_hook("session_start.py", dict(later, hook_event_name="SessionStart", source="startup"), self.root)
        self.assertIn("1 more record applies only to certain folders, tasks or commands", start.stdout)
        prompt = run_hook("prompt_submit.py", dict(later, hook_event_name="UserPromptSubmit",
                                                   prompt="Show me the last three commits on the main branch."),
                          self.root)
        self.assertIn(rec["what"], prompt.stdout)
        pre = run_hook("pre_tool_use.py", dict(later, hook_event_name="PreToolUse", tool_name="Bash",
                                               tool_input={"command": "git log --oneline -3 main --"}), self.root)
        out = json.loads(pre.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("(branches: trunk)", out["permissionDecisionReason"])
        allowed = run_hook("pre_tool_use.py", dict(later, hook_event_name="PreToolUse", tool_name="Bash",
                                                   tool_input={"command": "git log --oneline -3 trunk"}), self.root)
        self.assertNotIn("deny", allowed.stdout)
        self.assertIn("denied %s" % rec["id"], read(os.path.join(store.memory_dir(self.root), "log.md")))


if __name__ == "__main__":
    unittest.main()
