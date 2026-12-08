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


class ShellFormsTest(unittest.TestCase):
    """The command inside eval, backticks, a backslash-newline and a variable set on the same line is read too."""

    def test_git_stash_in_every_shell_form(self):
        rec = store.new_record("rule", "Never run `git stash`")
        import enforce
        for command in ("eval 'git stash'", 'eval "git stash"', "echo `git stash`", "git \\\nstash",
                        "g=git; $g stash", 'cmd="git stash"; $cmd', "$(git stash)", "xargs git stash",
                        'sh -c "git stash"', "sudo git stash", "git -C . stash",
                        "git stash list"):  # the pattern's words are a prefix: today's behaviour, kept
            with self.subTest(command=command):
                self.assertTrue(enforce.action_matches(rec, "Bash", {"command": command}, []))
        for command in ("echo 'git stash'", "git commit -m 'git stash'", "echo '`git stash`'", "git status"):
            with self.subTest(command=command):
                self.assertFalse(enforce.action_matches(rec, "Bash", {"command": command}, []))

    def test_simple_commands_sees_inside(self):
        self.assertIn(["git", "stash"], scopes.simple_commands("eval 'git stash'"))
        self.assertIn(["git", "stash"], scopes.simple_commands("echo `git stash`"))
        self.assertIn(["git", "stash"], scopes.simple_commands("git \\\nstash"))
        self.assertIn(["git", "stash"], scopes.simple_commands('cmd="git stash"; $cmd'))
        self.assertIn(["git", "stash"], scopes.simple_commands("g=git; ${g} stash"))


class ToolPatternSpellingsTest(unittest.TestCase):
    """A Bash tools pattern the model saved matches every spelling of its command, as a never-rule's implied
    commands do (scopes.spellings): the script by name, with run, and what it runs, bare or through a runner."""

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-spell-"))
        with open(os.path.join(self.root, "package.json"), "w") as f:
            json.dump({"scripts": {"db:push": "prisma db push", "test": "vitest"}}, f)
        open(os.path.join(self.root, "pnpm-lock.yaml"), "w").close()

    def tearDown(self):
        shutil.rmtree(self.root)

    def matches(self, rec, command):
        return scopes.tool_matches(rec, "Bash", {"command": command}, [], self.root)

    def test_a_script_pattern_matches_every_spelling(self):
        rec = rec_with(tools=["Bash:pnpm db:push*"])
        for command in ("pnpm db:push", "pnpm -C . db:push", "pnpm run db:push", "pnpm exec prisma db push"):
            with self.subTest(command=command):
                self.assertTrue(self.matches(rec, command))
        self.assertFalse(self.matches(rec, "pnpm test"))

    def test_the_spellings_are_worked_out_once_per_record(self):
        rec = rec_with(tools=["Bash:pnpm db:push*"])
        real = scopes.spellings
        calls = []

        def counting(*args, **kw):
            calls.append(args)
            return real(*args, **kw)

        scopes.spellings = counting
        try:
            for command in ("pnpm test", "pnpm run db:push", "git status"):
                self.matches(rec, command)
        finally:
            scopes.spellings = real
        self.assertEqual(len([c for c in calls if c[0].startswith("pnpm db:push")]), 1)

    def test_a_pattern_for_another_tool_is_unchanged(self):
        rec = rec_with(tools=["Edit:prisma/**"])
        self.assertTrue(scopes.tool_matches(rec, "Edit", {"file_path": "x"}, ["prisma/schema.prisma"], self.root))
        self.assertFalse(scopes.tool_matches(rec, "Edit", {"file_path": "x"}, ["src/a.ts"], self.root))
        self.assertFalse(scopes.tool_matches(rec, "Bash", {"command": "pnpm exec prisma db push"}, [], self.root))


class WrittenPathsTest(unittest.TestCase):
    """The files a shell command writes, for writers the plain path matcher does not see."""

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-written-"))
        for rel in ("wiki/families/x.md", "lib/a.ts"):
            os.makedirs(os.path.join(self.root, os.path.dirname(rel)), exist_ok=True)
            with open(os.path.join(self.root, rel), "w") as f:
                f.write("x\n")

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_writers(self):
        x = ["wiki/families/x.md"]
        cases = (
            ("git checkout -- wiki/families/x.md", x),
            ("git checkout main -- wiki/families/x.md", x),
            ("git restore wiki/families/x.md", x),
            ("git restore --staged wiki/families/x.md", []),
            ("git restore --staged --worktree wiki/families/x.md", x),
            ("git clean -f wiki/families", ["wiki/families"]),
            ("git clean -fd", ["**"]),
            ("git clean -n", []),
            ("prettier --write wiki/families/x.md", x),
            ('prettier -w "wiki/**/*.md"', ["wiki/**/*.md"]),  # a glob is kept as written
            ("eslint --fix lib/a.ts", ["lib/a.ts"]),
            ("biome format --write lib/a.ts", ["lib/a.ts"]),
            ("black lib/a.ts", ["lib/a.ts"]),
            ("ruff format lib/a.ts", ["lib/a.ts"]),
            ("gofmt -w lib/a.ts", ["lib/a.ts"]),
            ("rustfmt lib/a.ts", ["lib/a.ts"]),
            ("find wiki/families -name '*.bak' -delete", ["wiki/families/**"]),
            ("find wiki -type f -exec rm {} \;", ["wiki/**"]),
            ("find wiki/families -name '*.md' | xargs rm", ["wiki/families/**"]),
            ("ls wiki/families/*.md | xargs -0 rm", ["wiki/families/**"]),
            ("find wiki/families -name '*.md' | xargs -I{} rm {}", ["wiki/families/**"]),
            ("cd wiki/families && sed -i '' s/a/b/ x.md", x),
            ("cd wiki && cd families && touch y.md", ["wiki/families/y.md"]),
            ("(cd wiki/families; rm x.md)", x),
            # Commands that only read write nothing.
            ("git diff wiki/families/x.md", []),
            ("prettier --check wiki/families/x.md", []),
            ("grep -r pnpm wiki", []),
            ("find wiki -name '*.md'", []),
            ("black --check lib/a.ts", []),
            ("gofmt -l lib/a.ts", []),
            ("git checkout main", []),
        )
        for command, want in cases:
            with self.subTest(command=command):
                self.assertEqual(scopes.written_paths_in_command(command, self.root), want)

    def test_a_subshell_cd_ends_with_it(self):
        self.assertEqual(scopes.written_paths_in_command("(cd wiki; touch a.md); touch b.md", self.root),
                         ["wiki/a.md", "b.md"])

    def test_a_folder_written_whole_touches_the_rules_inside_it(self):
        self.assertTrue(scopes.glob_match("wiki/families/x.md", "wiki/families/**"))
        self.assertTrue(scopes.glob_match("wiki/families/**", "wiki/**"))
        self.assertTrue(scopes.glob_match("wiki/**", "wiki/families/**"))
        self.assertTrue(scopes.glob_match("src/generated/**", "**"))
        self.assertTrue(scopes.glob_match("wiki/families/x.md", "wiki/**/*.md"))
        self.assertFalse(scopes.glob_match("lib/a.ts", "wiki/families/**"))
        self.assertFalse(scopes.glob_match("wiki/families/x.json", "wiki/**/*.md"))
