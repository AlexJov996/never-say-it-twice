"""Apply a rule only where it belongs: path globs, tool patterns, task words, once per session, native rule files."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import scopes  # noqa: E402
import store  # noqa: E402
from tests.test_hooks import SESSION, read, run_hook  # noqa: E402


def rec_with(paths=(), tasks=(), tools=()):
    return store.new_record("rule", "x", paths=list(paths), tasks=list(tasks), tools=list(tools),
                            when="2026-12-07T10:00:00Z")


class GlobTest(unittest.TestCase):
    def test_globs(self):
        cases = [
            ("src/api/**", "src/api/users.ts", True), ("src/api/**", "src/api/v2/users.ts", True),
            ("src/api/**", "src/ui/App.tsx", False), ("src/api/**", "src/apiary/x.ts", False),
            ("src/api/*.ts", "src/api/users.ts", True), ("src/api/*.ts", "src/api/v2/users.ts", False),
            ("**/*.test.ts", "src/a/b.test.ts", True), ("**/*.test.ts", "b.test.ts", True),
            ("*.md", "docs/guide.md", True), ("Makefile", "build/Makefile", True),
            ("src/api", "src/api/users.ts", True), ("src/api/", "src/api/users.ts", True),
            ("./src/api/**", "src/api/users.ts", True), ("migrations/[0-9]*.sql", "migrations/001_init.sql", True),
            (".github/workflows/*", ".github/workflows/ci.yml", True), ("src/api/**", "", False),
            # "dir/**" is the folder too: deleting or moving it whole touches everything in it.
            ("src/generated/**", "src/generated", True), ("src/**", "src", True),
            ("src/generated/**", "src/generated-old", False),
        ]
        for pattern, path, want in cases:
            with self.subTest(pattern=pattern, path=path):
                self.assertEqual(scopes.glob_match(pattern, path), want)

    def test_tools(self):
        psql = rec_with(tools=["Bash:psql*"])
        for command, want in (("psql -U app mydb", True), ("ls", False), ("cd db && psql -c 'select 1'", True),
                              ("PGPASSWORD=x psql mydb", True), ("echo psql", False)):
            with self.subTest(command):
                self.assertEqual(scopes.tool_matches(psql, "Bash", {"command": command}, []), want)
        self.assertTrue(scopes.tool_matches(rec_with(tools=["Edit"]), "Edit", {}, []))
        self.assertFalse(scopes.tool_matches(rec_with(tools=["Edit"]), "Read", {}, []))
        self.assertTrue(scopes.tool_matches(rec_with(tools=["Edit:src/api/**"]), "Edit", {}, ["src/api/a.ts"]))
        self.assertFalse(scopes.tool_matches(rec_with(tools=["Edit:src/api/**"]), "Edit", {}, ["src/ui/a.ts"]))

    def test_tasks(self):
        deploy = rec_with(tasks=["deploy", "ci"])
        self.assertTrue(scopes.task_matches(deploy, "Deploying to staging now"))
        self.assertTrue(scopes.task_matches(deploy, "why is CI red?"))
        self.assertFalse(scopes.task_matches(deploy, "fix the circle icon"))
        self.assertFalse(scopes.task_matches(deploy, "fix the login bug"))


class DeliveryCase(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-scopes-"))

    def tearDown(self):
        shutil.rmtree(self.root)

    def add(self, what, **kw):
        return store.add_record(self.root, store.new_record(kw.pop("kind", "rule"), what, who="person", **kw))[0]

    def pre(self, tool, tool_input, session=SESSION):
        proc = run_hook("pre_tool_use.py", {"session_id": session, "cwd": self.root, "tool_name": tool,
                                            "tool_input": tool_input}, self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        if not proc.stdout.strip():
            return ""
        return json.loads(proc.stdout)["hookSpecificOutput"].get("additionalContext", "")

    def prompt(self, text, session=SESSION):
        proc = run_hook("prompt_submit.py", {"session_id": session, "cwd": self.root, "prompt": text}, self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout


class PathAndToolDeliveryTest(DeliveryCase):
    def test_api_rule_fires_for_api_files_only(self):
        rec = self.add("API handlers validate input with zod", why="bad payloads crashed prod",
                       paths=["src/api/**"])
        self.assertEqual(self.pre("Edit", {"file_path": os.path.join(self.root, "src/ui/App.tsx"),
                                           "old_string": "a", "new_string": "b"}), "")
        got = self.pre("Edit", {"file_path": os.path.join(self.root, "src/api/users.ts"),
                                "old_string": "a", "new_string": "b"})
        self.assertIn(rec["id"], got)
        self.assertIn("API handlers validate input with zod", got)
        self.assertIn("why: bad payloads crashed prod", got)
        self.assertIn("src/api/users.ts", got)

    def test_relative_paths_and_read_and_bash_paths(self):
        rec = self.add("Never hand-edit generated clients", paths=["src/generated/**"])
        self.assertIn(rec["id"], self.pre("Read", {"file_path": "src/generated/client.ts"}, session="s-read"))
        self.assertIn(rec["id"], self.pre("Bash", {"command": "sed -i '' s/a/b/ src/generated/x.ts"}, session="s-b"))
        self.assertEqual(self.pre("Bash", {"command": "cat src/app.ts"}, session="s-c"), "")
        # a Bash call is a moment for a path record when it writes there, not when it only reads
        self.assertEqual(self.pre("Bash", {"command": "cat src/generated/x.ts"}, session="s-d"), "")
        self.assertIn(rec["id"], self.pre("Bash", {"command": "echo x > src/generated/x.ts"}, session="s-e"))

    def test_psql_rule_fires_for_psql_only(self):
        rec = self.add("Run psql only against the replica", tools=["Bash:psql*"])
        self.assertEqual(self.pre("Bash", {"command": "ls"}), "")
        self.assertIn(rec["id"], self.pre("Bash", {"command": "psql -h replica mydb"}))

    def test_paths_and_tools_together_must_both_match(self):
        rec = self.add("Don't edit files in dist/ by hand", paths=["dist/**"], tools=["Edit", "Write"])
        self.assertEqual(self.pre("Edit", {"file_path": os.path.join(self.root, "src/ui/App.tsx"),
                                           "old_string": "a", "new_string": "b"}), "")
        self.assertEqual(self.pre("Read", {"file_path": os.path.join(self.root, "dist/app.js")}), "")
        self.assertIn(rec["id"], self.pre("Edit", {"file_path": os.path.join(self.root, "dist/app.js"),
                                                   "old_string": "a", "new_string": "b"}))

    def test_once_per_session(self):
        rec = self.add("API handlers validate input with zod", paths=["src/api/**"])
        edit = {"file_path": os.path.join(self.root, "src/api/users.ts"), "old_string": "a", "new_string": "b"}
        self.assertIn(rec["id"], self.pre("Edit", edit))
        self.assertEqual(self.pre("Edit", edit), "")
        self.assertIn(rec["id"], self.pre("Edit", edit, session="another-session"))
        gitignore = read(os.path.join(store.memory_dir(self.root), ".gitignore"))
        self.assertIn(".delivered/", gitignore)

    def test_compaction_shows_it_again(self):
        rec = self.add("API handlers validate input with zod", paths=["src/api/**"])
        edit = {"file_path": os.path.join(self.root, "src/api/users.ts"), "old_string": "a", "new_string": "b"}
        self.assertIn(rec["id"], self.pre("Edit", edit))
        run_hook("session_start.py", {"session_id": SESSION, "cwd": self.root, "source": "compact"}, self.root)
        self.assertIn(rec["id"], self.pre("Edit", edit))

    def test_project_wide_and_retired_records_are_not_delivered_here(self):
        self.add("Use pnpm")
        old = self.add("API handlers use joi", paths=["src/api/**"])
        store.retire(self.root, old["id"], "moved to zod")
        self.assertEqual(self.pre("Edit", {"file_path": os.path.join(self.root, "src/api/users.ts"),
                                           "old_string": "a", "new_string": "b"}), "")


class TaskDeliveryTest(DeliveryCase):
    def test_task_records_come_with_the_prompt_once(self):
        rec = self.add("Deploys go through scripts/release.sh", why="it tags the build", tasks=["deploy"])
        self.assertNotIn(rec["id"], self.prompt("fix the login bug"))
        out = self.prompt("please deploy to staging")
        self.assertIn(rec["id"], out)
        self.assertIn("why: it tags the build", out)
        self.assertNotIn(rec["id"], self.prompt("deploy again"))
        self.assertIn("remember.py", out)  # the standing instruction is still there


class RuleFileTest(DeliveryCase):
    def rule_file(self, rec_id):
        return os.path.join(store.rules_dir(self.root), rec_id + ".md")

    def test_written_for_path_records_and_removed_when_they_end(self):
        rec = self.add("API handlers validate input with zod", why="bad payloads crashed prod",
                       paths=["src/api/**", "src/server/*.ts"])
        text = read(self.rule_file(rec["id"]))
        self.assertTrue(text.startswith('---\npaths:\n  - "src/api/**"\n  - "src/server/*.ts"\n---\n'))
        self.assertIn("# API handlers validate input with zod", text)
        self.assertIn("Why: bad payloads crashed prod", text)
        task_only = self.add("Deploys go through the release script", tasks=["deploy"])
        self.assertFalse(os.path.exists(self.rule_file(task_only["id"])))
        store.retire(self.root, rec["id"], "done")
        self.assertFalse(os.path.exists(self.rule_file(rec["id"])))

    def test_superseded_record_loses_its_file_and_the_new_one_gets_one(self):
        old = self.add("Indent with tabs", paths=["Makefile"])
        new, replaced = store.add_record(self.root, store.new_record("rule", "Indent with spaces", paths=["Makefile"]))
        self.assertEqual(replaced["id"], old["id"])
        self.assertFalse(os.path.exists(self.rule_file(old["id"])))
        self.assertTrue(os.path.exists(self.rule_file(new["id"])))

    def test_files_of_the_persons_own_are_left_alone(self):
        os.makedirs(store.rules_dir(self.root))
        mine = os.path.join(store.rules_dir(self.root), "rule-20261207-abcdef.md")
        with open(mine, "w") as f:
            f.write("my own rule\n")
        self.add("Something else", paths=["docs/**"])
        self.assertEqual(read(mine), "my own rule\n")

    def test_nothing_scoped_reaches_claude_md(self):
        self.add("API handlers validate input with zod", paths=["src/api/**"])
        self.assertFalse(os.path.exists(os.path.join(self.root, "CLAUDE.md")))


if __name__ == "__main__":
    unittest.main()
