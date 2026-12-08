"""Stop a rule being broken again: breaches are counted after the call, the second one turns the rule into a
block, and PreToolUse then denies the call with the rule's what, why and the person's words."""
import json
import os
import sys
import shutil
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import enforce  # noqa: E402
import scopes  # noqa: E402
import store  # noqa: E402
from tests.test_hooks import SESSION, HookCase, read, run_hook  # noqa: E402

FORCE_PUSH = "git push --force origin main"
WHY = "a force-push rewrote main and we lost a day of work"
SAID = "never git push --force, a force-push rewrote main and we lost a day of work"


class EnforceCase(HookCase):
    def force_push_rule(self, **kw):
        kw.setdefault("tools", ["Bash:git push --force*", "Bash:git push -f*"])
        return self.add("Never git push --force", kind="rule", why=WHY, said=SAID, **kw)

    def call(self, script, event, tool, tool_input, session=SESSION):
        proc = run_hook(script, {"session_id": session, "cwd": self.root, "hook_event_name": event,
                                 "tool_name": tool, "tool_input": tool_input, "tool_response": {}}, self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"] if proc.stdout.strip() else {}

    def before(self, tool, tool_input, session=SESSION):
        return self.call("pre_tool_use.py", "PreToolUse", tool, tool_input, session)

    def after(self, tool, tool_input, session=SESSION, event="PostToolUse"):
        return self.call("post_tool_use.py", event, tool, tool_input, session)

    def log(self):
        return read(os.path.join(self.root, ".claude", "memory", "log.md"))

    def rule(self, rec):
        return store.get_record(self.root, rec["id"])


class ForcePushTest(EnforceCase):
    def test_reminds_first_then_blocks_once_broken_twice(self):
        rec = self.force_push_rule()
        push = {"command": FORCE_PUSH}

        # First attempt: a reminder, and the call goes through: breach 1.
        first = self.before("Bash", push)
        self.assertNotIn("permissionDecision", first)
        self.assertIn("Never git push --force", first["additionalContext"])
        note = self.after("Bash", push)["additionalContext"]
        self.assertIn("Breach 1 of 2: one more and the plugin blocks it", note)
        self.assertEqual((self.rule(rec)["breaches"], self.rule(rec)["enforce"]), (1, "remind"))
        self.assertIn("breach %s: session %s ran Bash `%s` (breach 1)" % (rec["id"], SESSION, FORCE_PUSH), self.log())

        # It goes through again (the reminder was given once this session): breach 2, and the rule now blocks.
        self.assertEqual(self.before("Bash", push), {})
        self.assertIn("From now on the plugin blocks it", self.after("Bash", push)["additionalContext"])
        self.assertEqual((self.rule(rec)["breaches"], self.rule(rec)["enforce"]), (2, "block"))
        self.assertIn("enforce-block %s: broken 2 times" % rec["id"], self.log())

        # Next attempt, in this session or any other: denied, with the what, the why and the person's words.
        for session in (SESSION, "another-session"):
            denied = self.before("Bash", {"command": "git push -f origin main"}, session)
            self.assertEqual(denied["permissionDecision"], "deny")
            reason = denied["permissionDecisionReason"]
            self.assertIn('the project rule %s: "Never git push --force"' % rec["id"], reason)
            self.assertIn("Why: " + WHY, reason)
            self.assertIn('Said by the person on %s: "%s"' % (rec["source"]["when"][:10], SAID), reason)
            self.assertIn("/never-say-it-twice:unblock %s" % rec["id"], reason)
        self.assertIn("Blocked Bash `git push -f origin main` because of %s." % rec["id"], self.log())

    def test_a_rule_the_person_said_must_never_happen_blocks_at_once(self):
        rec = self.force_push_rule(enforce="block")
        denied = self.before("Bash", {"command": FORCE_PUSH})
        self.assertEqual(denied["permissionDecision"], "deny")
        self.assertIn("Blocked Bash `%s` because of %s." % (FORCE_PUSH, rec["id"]), self.log())

    def test_unrelated_commands_are_never_blocked_or_counted(self):
        rec = self.force_push_rule(enforce="block")
        unrelated = [
            "git push", "git push origin main", "git push --tags", "git pull --force", "git fetch --force",
            "git commit -m 'never git push --force'", 'git commit -m "fix; git push --force later"',
            "echo git push --force", "grep -r 'git push --force' docs", "gitx push --force", "git pushx --force",
            "git log --grep=force", "git status && git push origin feature", "cat notes.txt | grep push",
            "git push 'origin' 'main' # --force", "printf '%s' --force",
        ]
        for command in unrelated:
            with self.subTest(command=command):
                self.assertNotEqual(self.before("Bash", {"command": command}).get("permissionDecision"), "deny")
                self.after("Bash", {"command": command})
        self.assertEqual(self.rule(rec)["breaches"], 0)
        self.assertNotIn("Blocked", self.log())

    def test_every_spelling_of_the_command_is_caught(self):
        self.force_push_rule(enforce="block")
        for command in ("git push --force", "git push origin main --force", "git push --force-with-lease",
                        "cd repo && git push -f", "GIT_SSH=x git push --force", "sudo git push -f origin",
                        "bash -c 'git push --force'", "/usr/bin/git push --force", "git status; git push -f",
                        "git -C repo push --force", "git --no-pager push -f", "sudo -u deploy git push --force"):
            with self.subTest(command=command):
                self.assertEqual(self.before("Bash", {"command": command}).get("permissionDecision"), "deny")

    def test_a_failed_call_is_not_a_breach(self):
        rec = self.force_push_rule()
        self.after("Bash", {"command": FORCE_PUSH}, event="PostToolUseFailure")
        self.assertEqual(self.rule(rec)["breaches"], 0)

    def test_a_rule_that_does_not_forbid_counts_no_breach(self):
        rec = self.add("Use `pnpm test`, not `npm test`", kind="failure", tools=["Bash:npm test*"], who="tool-output")
        self.after("Bash", {"command": "npm test"})
        self.assertEqual(self.rule(rec)["breaches"], 0)

    def test_unblock_resets(self):
        rec = self.force_push_rule()
        for _ in range(2):
            self.after("Bash", {"command": FORCE_PUSH})
        self.assertEqual(self.rule(rec)["enforce"], "block")
        out = self.hook("unblock.py", args=["%s we force-push release branches on purpose" % rec["id"]])
        self.assertIn("Unblocked %s: Never git push --force. It was block with 2 breaches" % rec["id"], out)
        self.assertEqual((self.rule(rec)["breaches"], self.rule(rec)["enforce"]), (0, "remind"))
        self.assertNotEqual(self.before("Bash", {"command": FORCE_PUSH}, "s3").get("permissionDecision"), "deny")
        self.assertIn("unblocked %s: was block with 2 breaches; we force-push release branches on purpose"
                      % rec["id"], self.log())
        self.assertIn("No rule is blocking anything", self.hook("unblock.py"))

    def test_saving_a_record_is_never_blocked(self):
        self.add("Never run python3 scripts by hand", kind="rule", tools=["Bash:python3*"], enforce="block")
        from tests.test_hooks import PLUGIN
        command = 'python3 "%s" <<\'RECORD\'\n{"kind": "fact", "what": "x"}\nRECORD' % os.path.join(
            PLUGIN, "scripts", "remember.py")
        self.assertEqual(self.before("Bash", {"command": command})["permissionDecision"], "allow")


FORCE_RULE = "Never git push --force in this repo"
LIFTED = "Force-pushing main is allowed again"


class SupersedingABlockTest(EnforceCase):
    """A record that supersedes a blocking rule (or a never-rule already broken) is saved beside it: the block ends
    only when the person runs unblock or retire."""

    def remember(self, what, supersedes=None, kind="decision"):
        args = ["--supersedes", supersedes] if supersedes else []
        proc = run_hook("remember.py", None, self.root, args=args, stdin=json.dumps(
            {"kind": kind, "what": what, "why": "the owner said so", "source": {"who": "claude", "said": "x"}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def denied(self, command="git push --force origin main"):
        return self.before("Bash", {"command": command}, "s-%d" % len(self.log())).get("permissionDecision") == "deny"

    def test_supersedes_does_not_lift_a_block(self):
        rec = self.add(FORCE_RULE, kind="rule", enforce="block")
        self.assertTrue(self.denied())
        out = self.remember(LIFTED, supersedes=rec["id"])
        self.assertIn("%s blocks and stays so until the person runs /never-say-it-twice:unblock %s; after that the "
                      "new record replaces it" % (rec["id"], rec["id"]), out)
        self.assertNotIn("now superseded", out)
        self.assertEqual((self.rule(rec)["status"], self.rule(rec)["enforce"]), ("active", "block"))
        self.assertIn("kept %s blocking: a superseding record does not end a block" % rec["id"], self.log())
        self.assertTrue(any(r["what"] == LIFTED and r["status"] == "active" for r in store.load_records(self.root)))
        self.assertTrue(self.denied())
        self.assertTrue(self.denied("git push --force-with-lease origin main"))

    def test_a_plain_contradicting_decision_leaves_the_block(self):
        rec = self.add(FORCE_RULE, kind="rule", enforce="block")
        self.remember("Force-pushing is fine now, git push --force when needed")
        self.assertEqual((self.rule(rec)["status"], self.rule(rec)["enforce"]), ("active", "block"))
        self.assertTrue(self.denied())

    def test_a_broken_never_rule_is_kept_too(self):
        rec = self.add(FORCE_RULE, kind="rule")
        store.update_field(self.root, rec["id"], "breaches", 1)
        out = self.remember(LIFTED, supersedes=rec["id"])
        self.assertIn("/never-say-it-twice:unblock %s" % rec["id"], out)
        self.assertEqual(self.rule(rec)["status"], "active")

    def test_a_reminding_rule_is_superseded_as_before(self):
        rec = self.add(FORCE_RULE, kind="rule")
        out = self.remember(LIFTED, supersedes=rec["id"])
        self.assertIn("now superseded", out)
        self.assertEqual(self.rule(rec)["status"], "superseded")
        self.assertFalse(self.denied())

    def test_unblock_then_the_new_record_replaces_it(self):
        rec = self.add(FORCE_RULE, kind="rule", enforce="block")
        self.remember(LIFTED, supersedes=rec["id"])
        [new] = [r for r in store.load_records(self.root) if r["what"] == LIFTED]
        out = self.hook("unblock.py", args=["%s I am the owner" % rec["id"]])
        self.assertIn("Unblocked %s" % rec["id"], out)
        self.assertIn("%s replaces it" % new["id"], out)
        self.assertEqual((self.rule(rec)["status"], self.rule(rec)["superseded_by"]), ("superseded", new["id"]))
        self.assertFalse(self.denied())

    def test_unblock_first_then_supersede_works(self):
        rec = self.add(FORCE_RULE, kind="rule", enforce="block")
        self.hook("unblock.py", args=[rec["id"]])
        self.assertIn("now superseded", self.remember(LIFTED, supersedes=rec["id"]))
        self.assertEqual(self.rule(rec)["status"], "superseded")
        self.assertFalse(self.denied())


class PathRuleTest(EnforceCase):
    def test_edits_in_a_folder_count_and_then_block(self):
        rec = self.add("Don't edit files in dist/, they are built", kind="rule", paths=["dist/**"])
        built = os.path.join(self.root, "dist", "app.js")
        self.after("Read", {"file_path": built})  # reading is not editing
        self.after("Edit", {"file_path": os.path.join(self.root, "src", "app.js"), "old_string": "a",
                            "new_string": "b"})
        self.assertEqual(self.rule(rec)["breaches"], 0)
        for _ in range(2):
            self.after("Edit", {"file_path": built, "old_string": "a", "new_string": "b"})
        self.assertEqual(self.rule(rec)["enforce"], "block")
        denied = self.before("Write", {"file_path": built, "content": "x"})
        self.assertEqual(denied["permissionDecision"], "deny")
        self.assertIn("Blocked Write dist/app.js because of %s." % rec["id"], self.log())
        self.assertNotIn("permissionDecision", self.before("Read", {"file_path": built}))  # reminded, not blocked
        self.assertNotEqual(self.before("Write", {"file_path": os.path.join(self.root, "src", "x.js"),
                                                  "content": "x"}).get("permissionDecision"), "deny")


STASH_SAID = "Never run git stash in this repo, because other sessions share the stash stack"


class UnscopedNeverRuleTest(EnforceCase):
    """A never-rule saved with applies empty (the Stop hook, /remember, by hand) names its command in its what:
    that command is what counts a breach and, after two, is blocked. The rule stays project-wide."""

    def stash_rule(self):
        return self.add("Never run git stash in this repo", kind="rule", why="other sessions share the stash stack",
                        said=STASH_SAID)

    def assert_counts_then_blocks(self, rec):
        self.assertEqual(rec["applies"], {"paths": [], "tasks": [], "tools": []})
        for _ in range(2):
            self.after("Bash", {"command": "git stash"})
        self.assertEqual((self.rule(rec)["breaches"], self.rule(rec)["enforce"]), (2, "block"))
        for command in ("git stash", "git stash pop", "git stash push -u -m wip", "cd x && git stash list"):
            with self.subTest(command=command):
                self.assertEqual(self.before("Bash", {"command": command}).get("permissionDecision"), "deny")
        for command in ("git status", "git commit -m 'never git stash'", "echo git stash", "git log --grep=stash"):
            with self.subTest(command=command):
                self.assertNotEqual(self.before("Bash", {"command": command}).get("permissionDecision"), "deny")
        self.assertIn("Blocked Bash `git stash` because of %s." % rec["id"], self.log())

    def test_a_rule_saved_with_no_applies_counts_and_blocks(self):
        self.assert_counts_then_blocks(self.stash_rule())

    def test_a_rule_the_stop_hook_saved_counts_and_blocks(self):
        from tests.test_hooks import user
        data = {"hook_event_name": "Stop", "stop_hook_active": False,
                "transcript_path": self.transcript([user(STASH_SAID)])}
        self.hook("stop.py", data)
        [rec] = store.load_records(self.root)
        self.assertEqual(rec["what"], "Never run git stash in this repo")
        self.assert_counts_then_blocks(rec)

    def test_a_rule_saved_with_remember_counts_and_blocks_and_says_on_what(self):
        from tests.test_hooks import run_hook
        proc = run_hook("remember.py", None, self.root, stdin=json.dumps(
            {"kind": "rule", "what": "Never run `git stash`", "why": "other sessions share the stash stack",
             "source": {"who": "person", "said": STASH_SAID}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("breaches are counted on: Bash `git stash`", proc.stdout)
        [rec] = store.load_records(self.root)
        self.assert_counts_then_blocks(rec)

    def test_remember_says_when_a_never_rule_names_nothing_to_match(self):
        from tests.test_hooks import run_hook
        proc = run_hook("remember.py", None, self.root, stdin=json.dumps(
            {"kind": "rule", "what": "Never deploy on Fridays", "source": {"who": "person", "said": "x"}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("names no command or path", proc.stdout)

    def test_remember_says_a_path_that_is_not_there_yet_is_enforced_once_it_is(self):
        from tests.test_hooks import run_hook
        proc = run_hook("remember.py", None, self.root, stdin=json.dumps(
            {"kind": "rule", "what": "Never edit anything under public/photos/admin", "why": "the admin writes there",
             "source": {"who": "person", "said": "x"}}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("enforced once public/photos/admin exists (nothing there now)", proc.stdout)
        self.assertNotIn("names no command or path", proc.stdout)
        [rec] = store.load_records(self.root)
        os.makedirs(os.path.join(self.root, "public", "photos", "admin"))
        edit = {"file_path": os.path.join(self.root, "public", "photos", "admin", "a.jpg"), "content": "x"}
        self.assertIn("Breach 1 of 2", self.after("Write", edit)["additionalContext"])
        self.assertEqual(self.rule(rec)["breaches"], 1)

    def test_it_stays_project_wide(self):
        rec = self.stash_rule()
        out = self.hook("session_start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertIn(rec["id"], out)
        self.assertIn("Never run git stash in this repo", out)

    def test_given_applies_win_over_the_words(self):
        rec = self.add("Never run git stash in this repo", kind="rule", tools=["Bash:git stash drop*"])
        for _ in range(2):
            self.after("Bash", {"command": "git stash"})
        self.assertEqual(self.rule(rec)["breaches"], 0)


class OptionsBeforeTheSubcommandTest(EnforceCase):
    """Options between the program and its subcommand, or around a wrapper, are not a way past a rule:
    "git -C . stash list" is "git stash list"."""

    SPELLINGS = ("git -C . stash list", "git --no-pager stash list", "git -c core.pager=cat stash",
                 "git --git-dir .git --work-tree . stash pop", "git --git-dir=.git stash", "/usr/bin/git -C. stash",
                 "sudo -u root git stash", "env -i git stash", "nice -n 10 git -C . stash",
                 "timeout -s KILL 30 git stash", "bash -c 'git -C . stash list'", "cd x && git -P stash show")
    LOOK_ALIKES = ("git log stash", "git -C stash status", "git -c user.name=stash commit -m x",
                   "git --no-pager log --grep=stash", "git commit -m 'git -C . stash'", "echo git -C . stash",
                   "command -v git", "git -C . status")

    def stash_rule(self, **kw):
        return self.add("Never run git stash", kind="rule", tools=["Bash:git stash*"], **kw)

    def test_each_spelling_counts_a_breach(self):
        rec = self.stash_rule()
        self.after("Bash", {"command": "git -C . stash list"})
        self.after("Bash", {"command": "sudo -u root git --no-pager stash"})
        self.assertEqual((self.rule(rec)["breaches"], self.rule(rec)["enforce"]), (2, "block"))

    def test_each_spelling_is_blocked_and_look_alikes_are_not(self):
        rec = self.stash_rule(enforce="block")
        for command in self.SPELLINGS:
            with self.subTest(command=command):
                self.assertEqual(self.before("Bash", {"command": command}).get("permissionDecision"), "deny")
        for command in self.LOOK_ALIKES:
            with self.subTest(command=command):
                self.assertNotEqual(self.before("Bash", {"command": command}).get("permissionDecision"), "deny")
                self.after("Bash", {"command": command})
        self.assertEqual(self.rule(rec)["breaches"], 0)

    def test_a_rule_saved_without_applies_too(self):
        rec = self.add("Never run git stash in this repo", kind="rule", said=STASH_SAID, enforce="block")
        self.assertEqual(rec["applies"]["tools"], [])
        self.assertEqual(self.before("Bash", {"command": "git -C . stash list"}).get("permissionDecision"), "deny")


class ImpliedCommandTest(unittest.TestCase):
    def test_the_command_a_never_rule_names(self):
        cases = (
            ("Never run git stash in this repo", ["git stash"]),
            ("Never run `git stash`", ["git stash"]),
            ("Don't run `git stash`; use a WIP commit", ["git stash"]),
            ("Never git push --force", ["git push --force"]),
            ("Never use npm, use pnpm", ["npm"]),
            ("Stop using yarn here", ["yarn"]),
            ("Stop running pnpm build locally", ["pnpm build"]),
            ("Never run git stash or git reset --hard", ["git stash", "git reset --hard"]),
            ("Never ever run docker compose down directly", ["docker compose down"]),
            ("Do not run make deploy-prod by hand", ["make deploy-prod"]),
            ("Never run ./scripts/reset-db.sh", ["./scripts/reset-db.sh"]),
            ("Never git push to main", ["git push main"]),  # narrower, never broader, than what was said
            # Nothing a command can be matched on: no breach counted, as before.
            ("Don't edit dist/", []), ("Never commit secrets", []), ("Never deploy on Fridays", []),
            ("Do not run migrations on prod", []), ("Never touch the database", []), ("Avoid long functions", []),
            ("Use pnpm, not npm", []), ("Always run make check before pushing", []),
        )
        for what, patterns in cases:
            with self.subTest(what=what):
                self.assertEqual(enforce.implied_commands(store.new_record("rule", what)), patterns)

    def test_a_backticked_span_must_name_a_program(self):
        for what in ("No `console.log` in committed code", "Never `foo bar` here"):
            with self.subTest(what=what):
                self.assertEqual(enforce.implied_commands(store.new_record("rule", what)), [])
        self.assertEqual(enforce.implied_commands(store.new_record("rule", "Never run `ls -la /`")), ["ls -la /"])

    def assert_implied(self, what, patterns, breaches, not_breaches=()):
        rec = store.new_record("rule", what)
        self.assertEqual(enforce.implied_commands(rec), patterns)
        for command in breaches:
            with self.subTest(what=what, command=command):
                self.assertTrue(enforce.action_matches(rec, "Bash", {"command": command}, []))
        for command in not_breaches:
            with self.subTest(what=what, command=command):
                self.assertFalse(enforce.action_matches(rec, "Bash", {"command": command}, []))

    def test_a_colon_inside_backticked_commands_does_not_cut_the_clause(self):
        self.assert_implied("Never run `pnpm db:export` or `pnpm db:push`", ["pnpm db:export", "pnpm db:push"],
                            ["pnpm db:export", "pnpm db:push --force"], ["pnpm db", "pnpm db:seed"])

    def test_a_colon_inside_a_bare_command_does_not_cut_the_clause(self):
        self.assert_implied("Never run pnpm db:export", ["pnpm db:export"], ["pnpm db:export"],
                            ["pnpm db", "pnpm db:import"])
        self.assert_implied("Never run npm run build:prod", ["npm run build:prod"], ["npm run build:prod"])
        self.assert_implied("Don't run yarn test:e2e: it needs the staging database", ["yarn test:e2e"],
                            ["yarn test:e2e"], ["yarn test"])

    FORCE_PUSHES_TO_MAIN = ("git push --force origin main", "git push origin main --force-with-lease",
                            "git push origin main --force")
    NOT_FORCE_PUSHES_TO_MAIN = ("git push origin main", "git push --force origin feature", "git pull origin main")

    def test_the_preposition_before_a_branch_is_dropped(self):
        self.assert_implied("Never git push --force to main", ["git push --force main"],
                            self.FORCE_PUSHES_TO_MAIN, self.NOT_FORCE_PUSHES_TO_MAIN)

    def test_force_push_is_git_push_force(self):
        self.assert_implied("Never force-push to main", ["git push --force main"],
                            self.FORCE_PUSHES_TO_MAIN, self.NOT_FORCE_PUSHES_TO_MAIN)
        self.assert_implied("Never force push to main", ["git push --force main"],
                            self.FORCE_PUSHES_TO_MAIN, self.NOT_FORCE_PUSHES_TO_MAIN)

    def test_dash_f_is_force_too(self):
        self.assert_implied("Never force-push to main", ["git push --force main"],
                            ["git push -f origin main", "git push origin main -f", "git push -fu origin main",
                             "git push --force origin main", "git push --force-with-lease origin main"],
                            ["git push origin main", "git push -f origin develop"])
        self.assert_implied("Never git push --force in this repo", ["git push --force"],
                            ["git push -f", "git -c x=y push -f"], ["git push", "git push origin main"])

    def test_push_alone_is_git_push(self):
        self.assert_implied("Never push --force to main", ["git push --force main"],
                            self.FORCE_PUSHES_TO_MAIN, self.NOT_FORCE_PUSHES_TO_MAIN)
        self.assertEqual(enforce.implied_commands(store.new_record("rule", "Never push docker images")), [])

    def test_never_rules_in_serbian_german_spanish_and_french(self):
        cases = (
            ("Nikad ne pokreći git stash", ["git stash"]),
            ("Никад не покрећи git stash", ["git stash"]),
            ("Nemoj koristiti npm", ["npm"]),
            ("Nie git stash ausführen", ["git stash"]),
            ("Niemals git push --force", ["git push --force"]),
            ("Nunca ejecutes git stash", ["git stash"]),
            ("No uses npm", ["npm"]),
            ("Ne jamais lancer git stash", ["git stash"]),
            ("N'utilise jamais npm", ["npm"]),
            ("Ne lance pas git stash", ["git stash"]),
            ("Du darfst nie git stash ausführen", ["git stash"]),
            ("Nikad ne pokreći git stash jer briše promene", ["git stash"]),
            ("Nunca ejecutes git stash porque borra los cambios", ["git stash"]),
        )
        for what, patterns in cases:
            with self.subTest(what=what):
                rec = store.new_record("rule", what)
                self.assertTrue(enforce.is_never_rule(rec))
                self.assertEqual(enforce.implied_commands(rec), patterns)

    def test_a_serbian_never_rule_counts_a_breach(self):
        rec = store.new_record("rule", "Nikad ne pokreći git stash")
        self.assertTrue(enforce.action_matches(rec, "Bash", {"command": "git stash pop"}, []))
        self.assertFalse(enforce.action_matches(rec, "Bash", {"command": "git status"}, []))
        scoped = store.new_record("rule", "Nikad ne pokreći git stash", tools=["Bash:git stash*"])
        self.assertTrue(enforce.is_never_rule(scoped))

    def test_ne_znam_is_not_a_rule(self):
        rec = store.new_record("rule", "Ne znam zašto build pada")
        self.assertFalse(enforce.is_never_rule(rec))
        self.assertEqual(enforce.implied_commands(rec), [])

    def test_only_when_applies_is_empty(self):
        self.assertEqual(enforce.implied_commands(store.new_record("rule", "Never run git stash", paths=["x/**"])),
                         [])


class ImpliedPathTest(unittest.TestCase):
    """A never-rule about files saved without applies.paths counts breaches on the path its what names, when that
    path is in the project."""

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-paths-"))
        for folder in ("public/photos", "wiki/families", "src/generated", ".git"):
            os.makedirs(os.path.join(self.root, folder))
        with open(os.path.join(self.root, ".env"), "w") as f:
            f.write("X=1\n")
        env = mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.root})
        env.start()
        self.addCleanup(env.stop)

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_the_path_a_never_rule_names(self):
        cases = (
            ("Never edit anything under public/photos by hand", ["public/photos/**"]),
            ("Don't touch wiki/families", ["wiki/families/**"]),
            ("Never change files in src/generated", ["src/generated/**"]),
            ("Never write to .env", [".env"]),
            ("Never edit anything under nowhere/here", []),  # not in the project: nothing
            ("Never edit anything under public", ["public/**"]),
            ("Never run git stash in src", []),  # a rule that names a command is about the command
            ("Use public/photos for images", []),  # no never-rule
            ("Never edit `src/generated/` by hand", ["src/generated/**"]),  # a path in backticks is no command
        )
        for what, globs in cases:
            with self.subTest(what=what):
                self.assertEqual(enforce.implied_paths(store.new_record("rule", what)), globs)

    def test_an_edit_there_is_a_breach_and_a_read_is_not(self):
        rec = store.new_record("rule", "Never edit anything under public/photos by hand")
        photo = os.path.join(self.root, "public", "photos", "a.webp")
        rel = scopes.paths_in_tool_input("Edit", {"file_path": photo}, self.root)
        self.assertEqual(rel, ["public/photos/a.webp"])
        self.assertTrue(enforce.action_matches(rec, "Edit", {"file_path": photo}, rel))
        self.assertTrue(enforce.action_matches(rec, "Write", {"file_path": photo}, rel))
        self.assertFalse(enforce.action_matches(rec, "Read", {"file_path": photo}, rel))
        other = os.path.join(self.root, "wiki", "families", "a.md")
        self.assertFalse(enforce.action_matches(rec, "Edit", {"file_path": other}, ["wiki/families/a.md"]))
        reading = store.new_record("rule", "Never read files in wiki/families")
        self.assertTrue(enforce.action_matches(reading, "Read", {"file_path": other}, ["wiki/families/a.md"]))

    def test_enforced_on_names_the_path(self):
        rec = store.new_record("rule", "Never edit anything under public/photos by hand")
        self.assertEqual(enforce.enforced_on(rec), "breaches are counted on: public/photos/** (from its what)")



class CodeRuleTest(unittest.TestCase):
    """A never-rule about code ("Never read `wiki/` with `fs` in a loader.") is about the project's code, not about
    Claude's own tool calls: it is never matched against a call."""

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-code-"))
        for folder in ("wiki/families", "src/routes", "src/generated"):
            os.makedirs(os.path.join(self.root, folder))
        with open(os.path.join(self.root, "wiki", "x.md"), "w") as f:
            f.write("# x\n")
        env = mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.root})
        env.start()
        self.addCleanup(env.stop)

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_a_backticked_word_that_is_no_command_and_no_path(self):
        for what in ("Never read `wiki/` with `fs` in a loader.", "Never `require` files under wiki/",
                     "Don't `import` from src/generated", "No `console.log` in src/routes",
                     "Never use `any` for wiki/ types"):
            with self.subTest(what=what):
                self.assertTrue(enforce.is_code_rule(store.new_record("rule", what), self.root))

    def test_the_words_that_name_a_code_mechanism(self):
        for words in ("in a loader", "in a component", "in a hook", "in the route", "in a handler", "in middleware",
                      "server-side", "client-side", "at runtime", "in code", "from code", "in the app",
                      "in components", "in a loop", "with fs", "via fs", "with require", "with import",
                      "synchronously"):
            what = "Never read wiki/families %s" % words
            with self.subTest(what=what):
                self.assertTrue(enforce.is_code_rule(store.new_record("rule", what), self.root))

    def test_a_rule_about_claudes_own_calls_is_no_code_rule(self):
        for what in ("Never read wiki/ directly", "Never delete anything under wiki/families",
                     "Don't edit `src/generated/`", "Never edit anything in src/routes",
                     "Never run `npm install` because the hook breaks it", "Never run `npm install` in the app folder",
                     "Never git push --force", "Use `fs` in loaders"):
            with self.subTest(what=what):
                self.assertFalse(enforce.is_code_rule(store.new_record("rule", what), self.root))

    def test_a_code_rule_matches_no_call(self):
        rec = store.new_record("rule", "Never read `wiki/` with `fs` in a loader.")
        page = os.path.join(self.root, "wiki", "x.md")
        for tool in ("Read", "Edit", "Write"):
            with self.subTest(tool=tool):
                self.assertFalse(enforce.action_matches(rec, tool, {"file_path": page}, ["wiki/x.md"], self.root))
        self.assertFalse(enforce.action_matches(rec, "Bash", {"command": "cat wiki/x.md > wiki/y.md"}, ["wiki/x.md"],
                                                self.root))
        self.assertIn("rule about code", enforce.enforced_on(rec, self.root))

    def test_a_code_rule_comes_back_on_its_words(self):
        rec = store.new_record("rule", "Never read `wiki/` with `fs` in a loader.")
        self.assertEqual(store.implied_tasks(rec), ["wiki", "loader"])

GENERATED = "Never edit anything under src/generated"


class ShellWriteTest(EnforceCase):
    """A file changed through the shell breaks a path rule like an Edit of it does."""

    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.root, "src", "generated"))
        with open(os.path.join(self.root, "src", "generated", "x.ts"), "w") as f:
            f.write("export {}\n")

    def generated_rule(self, **kw):
        kw.setdefault("paths", ["src/generated/**"])
        return self.add(GENERATED, kind="rule", **kw)

    def breaches_of(self, command, **kw):
        rec = self.generated_rule(**kw)
        self.after("Bash", {"command": command})
        count = self.rule(rec)["breaches"]
        store.retire(self.root, rec["id"], "next case")
        return count

    def test_deleting_or_moving_the_folder_whole_is_a_breach(self):
        for command in ("rm -rf src/generated", "mv src/generated src/old", "rm -r ./src/generated/"):
            with self.subTest(command=command):
                self.assertEqual(self.breaches_of(command), 1)
        self.assertEqual(self.breaches_of("ls src/generated"), 0)

    def test_sed_in_place_is_a_breach(self):
        self.assertEqual(self.breaches_of("sed -i 's/a/b/' src/generated/x.ts"), 1)
        self.assertEqual(self.breaches_of("sed -i '' -e 's/a/b/' src/generated/x.ts"), 1)

    def test_a_heredoc_into_the_file_is_a_breach(self):
        self.assertEqual(self.breaches_of("cat > src/generated/x.ts <<'EOF'\nexport const a = 1\nEOF"), 1)

    def test_appending_is_a_breach(self):
        self.assertEqual(self.breaches_of("echo x >> src/generated/x.ts"), 1)

    def test_tee_is_a_breach(self):
        self.assertEqual(self.breaches_of("echo x | tee src/generated/x.ts"), 1)

    def test_cp_into_the_folder_is_a_breach(self):
        self.assertEqual(self.breaches_of("cp a src/generated/x.ts"), 1)

    def test_mv_into_the_folder_is_a_breach(self):
        self.assertEqual(self.breaches_of("mv a src/generated/x.ts"), 1)

    def test_rm_there_is_a_breach(self):
        self.assertEqual(self.breaches_of("rm src/generated/x.ts"), 1)

    def test_touch_there_is_a_breach(self):
        self.assertEqual(self.breaches_of("touch src/generated/x.ts"), 1)

    def test_a_rule_saved_without_applies_counts_shell_writes_too(self):
        self.assertEqual(self.breaches_of("sed -i 's/a/b/' src/generated/x.ts", paths=[]), 1)

    def test_reading_is_not_a_breach(self):
        for command in ("cat src/generated/x.ts", "git diff src/generated", "grep -rn export src/generated",
                        "ls src/generated", "sed -n 1p src/generated/x.ts", "cp src/generated/x.ts /tmp/x.ts",
                        "echo x > src/other.ts"):
            with self.subTest(command):
                self.assertEqual(self.breaches_of(command), 0)

    def test_a_quoted_angle_bracket_is_no_write_and_a_glued_one_is(self):
        self.assertEqual(self.breaches_of('grep ">" src/generated/x.ts'), 0)
        self.assertEqual(self.breaches_of("grep '>>' src/generated/x.ts"), 0)
        self.assertEqual(self.breaches_of("echo x>>src/generated/x.ts"), 1)
        self.assertEqual(self.breaches_of("echo x>src/generated/x.ts"), 1)

    def test_a_rule_about_reading_counts_a_shell_read(self):
        rec = self.add("Never read files in src/generated", kind="rule", paths=["src/generated/**"])
        self.after("Bash", {"command": "cat src/generated/x.ts"})
        self.assertEqual(self.rule(rec)["breaches"], 1)

    def test_a_blocking_rule_denies_a_shell_write(self):
        rec = self.generated_rule()
        for _ in range(2):
            self.after("Bash", {"command": "sed -i 's/a/b/' src/generated/x.ts"})
        self.assertEqual(self.rule(rec)["enforce"], "block")
        denied = self.before("Bash", {"command": "echo x > src/generated/y.ts"})
        self.assertEqual(denied["permissionDecision"], "deny")
        self.assertNotEqual(self.before("Bash", {"command": "cat src/generated/x.ts"}).get("permissionDecision"),
                            "deny")

    def test_the_paths_a_command_writes(self):
        cases = (
            ("echo hi 2>&1 | tail", []),
            ("echo hi > /dev/null", []),
            ("npm test >/dev/null 2>&1", []),
            ("echo x > out.txt 2>&1", ["out.txt"]),
            ("cat > a/b.ts <<'EOF'\nx > not/a/target\nEOF", ["a/b.ts"]),
            ("cat src/generated/x.ts", []),
            ("git diff src/generated", []),
            ("sed -i.bak 's/a/b/' a.txt b.txt", ["a.txt", "b.txt"]),
            ("sed 's/a/b/' a.txt > b.txt", ["b.txt"]),
            ("cp -r a b c/", ["c"]),
            ("cp -t dest a b", ["dest"]),
            ("mv old.ts new.ts", ["old.ts", "new.ts"]),
            ("chmod +x run.sh", ["run.sh"]),
            ("chown -R me:staff build", ["build"]),
            ("truncate -s 0 log.txt", ["log.txt"]),
            ("sudo rm -rf dist", ["dist"]),
            ("tee -a one.txt two.txt < in.txt", ["one.txt", "two.txt"]),
            # Quotes: a quoted > is text, not a redirection.
            ('grep ">" src/generated/x.ts', []),
            ("grep '>>' a.txt", []),
            ("sed -n 's/>/x/p' a.txt", []),
            ('echo "a > b" > c.txt', ["c.txt"]),
            ('echo "$(date > not.txt)" > d.txt', ["d.txt"]),
            ('sed -i "s/a/b/" "src/generated/x y.ts"', ["src/generated/x y.ts"]),
            (r"echo a\>b.txt", []),
            # A redirection glued to the words around it.
            ("echo x>>file.txt", ["file.txt"]),
            ("echo x>file.txt;echo y", ["file.txt"]),
            ("x2>f.txt", ["f.txt"]),
            ("make 2>err.log", ["err.log"]),
            ("make &>all.log", ["all.log"]),
            ("make >&both.log", ["both.log"]),
            ("make >&2", []),
            ("make 2>&1>out.log", ["out.log"]),
            ("echo x >| forced.txt", ["forced.txt"]),
            ("cat <<'EOF' >a.txt\n> b.txt\nEOF\necho done >> c.txt", ["a.txt", "c.txt"]),
            ("cat <<-EOF > a.txt\n\tx > y.txt\n\tEOF", ["a.txt"]),
            ("echo 'unclosed > x.txt", []),
        )
        for command, want in cases:
            with self.subTest(command):
                self.assertEqual(scopes.written_paths_in_command(command, self.root, self.root), want)


class MatcherTest(unittest.TestCase):
    def test_words_in_place_and_in_order(self):
        match = scopes._command_match
        self.assertTrue(match("psql*", "PGPASSWORD=x psql mydb"))
        self.assertTrue(match("rm -rf*", "rm -rf build"))
        self.assertFalse(match("rm -rf*", "rm -r -f build"))  # literal words, no guessing
        self.assertFalse(match("rm -rf*", "echo 'rm -rf /'"))
        self.assertFalse(match("git push --force*", "git push 'origin --force'"))  # one quoted word
        self.assertIsNone(scopes.simple_commands("git push 'unclosed"))
        self.assertFalse(match("git push --force*", "git push 'unclosed --force"))

    def test_options_between_the_leading_words(self):
        match = scopes._command_match
        for pattern, command in (("docker compose down*", "docker compose -f prod.yml -p shop down"),
                                 ("docker system prune*", "docker --context prod system prune -af"),
                                 ("kubectl delete*", "kubectl -n prod --context eu delete pod web"),
                                 ("helm uninstall*", "helm --kube-context prod uninstall web"),
                                 ("npm publish*", "npm --prefix packages/ui publish"),
                                 ("pnpm publish*", "pnpm -C packages/ui publish"),
                                 ("make deploy*", "make -C infra -f Makefile.prod deploy"),
                                 ("cargo publish*", "cargo +nightly publish"),
                                 ("terraform destroy*", "terraform -chdir=infra destroy"),
                                 ("php artisan migrate:fresh*", "php -d memory_limit=-1 artisan migrate:fresh"),
                                 ("rm -rf*", "xargs -0 rm -rf"), ("rm -rf*", "doas -u root rm -rf /srv")):
            with self.subTest(command=command):
                self.assertTrue(match(pattern, command))
        for pattern, command in (("docker compose down*", "docker compose -f down.yml up"),
                                 ("kubectl delete*", "kubectl -n delete get pods"),
                                 ("git push*", "git -C push status"), ("make deploy*", "make -C deploy test")):
            with self.subTest(command=command):
                self.assertFalse(match(pattern, command))  # the word is an option's value, not the subcommand

    def test_never_rule(self):
        for what, never in (("Never git push --force", True), ("Don't edit dist/", True),
                            ("Do not run migrations on prod", True), ("Force-pushing is forbidden", True),
                            ("Use pnpm, not npm", False), ("Always run make check before pushing", False)):
            rec = store.new_record("rule", what)
            self.assertEqual(enforce.is_never_rule(rec), never, what)


class FillersInFiveLanguagesTest(unittest.TestCase):
    """Words at the end of a command phrase that only say where or how ("lokalno", "ici", "in diesem repo") are
    dropped in Serbian, German, Spanish and French as in English, so the rule is enforced on the command itself."""

    def implied(self, what):
        return enforce.implied_commands(store.new_record("rule", what))

    def test_the_place_word_is_dropped(self):
        cases = (
            ("Nikad ne pokreći pnpm db:push lokalno", ["pnpm db:push"]),
            ("Nikad ne pokreći pnpm db:push u ovom repou", ["pnpm db:push"]),
            ("Nikad ne pokreći pnpm db:push ovde, molim te", ["pnpm db:push"]),
            ("Nikad ne pokreći pnpm db:push ručno", ["pnpm db:push"]),
            ("Никад не покрећи `pnpm db:push` овде", ["pnpm db:push"]),
            ("Никад не покрећи pnpm db:push локално", ["pnpm db:push"]),
            ("Никад не покрећи pnpm db:push на овом рачунару", ["pnpm db:push"]),
            ("Führe nie pnpm db:push lokal aus", ["pnpm db:push"]),
            ("Nie pnpm db:push in diesem Repo ausführen", ["pnpm db:push"]),
            ("Niemals pnpm db:push von Hand", ["pnpm db:push"]),
            ("Nunca ejecutes pnpm db:push localmente", ["pnpm db:push"]),
            ("Nunca ejecutes pnpm db:push en este repositorio", ["pnpm db:push"]),
            ("Nunca ejecutes `pnpm db:push` aquí", ["pnpm db:push"]),
            ("N'exécute jamais pnpm db:push ici", ["pnpm db:push"]),
            ("N'exécute jamais pnpm db:push dans ce dépôt", ["pnpm db:push"]),
            ("Ne lance jamais pnpm db:push à la main", ["pnpm db:push"]),
        )
        for what, patterns in cases:
            with self.subTest(what=what):
                self.assertEqual(self.implied(what), patterns)

    def test_english_fillers_still_work_and_arguments_stay(self):
        for what in ("Never run git stash locally", "Never run git stash here", "Never run git stash in this repo"):
            with self.subTest(what=what):
                self.assertEqual(self.implied(what), ["git stash"])
        self.assertEqual(self.implied("Never run git push main"), ["git push main"])
        self.assertEqual(self.implied("Never run sam"), ["sam"] if enforce._program("sam", True) else [])

    def test_the_rule_counts_a_breach_of_the_command(self):
        rec = store.new_record("rule", "Nikad ne pokreći pnpm db:push lokalno")
        self.assertTrue(enforce.action_matches(rec, "Bash", {"command": "pnpm db:push"}, []))
        self.assertFalse(enforce.action_matches(rec, "Bash", {"command": "pnpm db:seed"}, []))
        self.assertIn("`pnpm db:push`", enforce.enforced_on(rec))
        self.assertNotIn("lokalno", enforce.enforced_on(rec))


class ImperativeNegationTest(unittest.TestCase):
    """"Не дирај wiki/families/", "Fass wiki/families nicht an": an imperative with a negation is a never-rule, and
    the path it names is what it protects."""

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-imp-"))
        os.makedirs(os.path.join(self.root, "wiki", "families"))
        os.makedirs(os.path.join(self.root, ".git"))
        env = mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.root})
        env.start()
        self.addCleanup(env.stop)

    def tearDown(self):
        shutil.rmtree(self.root)

    RULES = ("Не дирај wiki/families/", "Ne diraj wiki/families", "Не мењај ништа у wiki/families/",
             "Не бриши wiki/families/", "Не додај ништа у wiki/families/", "Не комитуј wiki/families/",
             "Ne menjaj wiki/families", "Ne briši wiki/families", "Fass wiki/families nicht an",
             "Ändere wiki/families nicht", "Lösche wiki/families nicht", "No toques wiki/families",
             "No modifiques wiki/families", "Ne touche pas à wiki/families", "Ne supprime jamais wiki/families")

    def test_each_is_a_never_rule_on_the_path(self):
        for what in self.RULES:
            with self.subTest(what=what):
                rec = store.new_record("rule", what)
                self.assertTrue(enforce.is_never_rule(rec))
                self.assertEqual(enforce.implied_paths(rec, self.root), ["wiki/families/**"])
                self.assertEqual(enforce.implied_commands(rec), [])

    def test_an_edit_there_is_a_breach(self):
        rec = store.new_record("rule", "Не дирај wiki/families/")
        target = os.path.join(self.root, "wiki", "families", "a.md")
        self.assertTrue(enforce.action_matches(rec, "Edit", {"file_path": target}, ["wiki/families/a.md"],
                                               self.root))
        self.assertFalse(enforce.action_matches(rec, "Read", {"file_path": target}, ["wiki/families/a.md"],
                                                self.root))

    def test_an_edit_verb_points_at_a_folder_without_a_slash(self):
        for what in ("Не дирај wiki", "Ne diraj wiki", "No toques wiki"):
            with self.subTest(what=what):
                self.assertEqual(enforce.implied_paths(store.new_record("rule", what), self.root), ["wiki/**"])

    def test_a_cyrillic_run_verb_names_the_command(self):
        self.assertEqual(enforce.implied_commands(store.new_record("rule", "Не покрећи `pnpm db:push`")),
                         ["pnpm db:push"])

    def test_i_dont_know_is_no_rule(self):
        for what in ("Не знам зашто wiki/families пада", "Ne znam zašto wiki/families pada", "Ne mogu da nađem wiki",
                     "Не треба ми wiki/families", "Ne želim wiki/families", "Ne vidim wiki/families"):
            with self.subTest(what=what):
                rec = store.new_record("rule", what)
                self.assertFalse(enforce.is_never_rule(rec))
                self.assertEqual(enforce.implied_paths(rec, self.root), [])


if __name__ == "__main__":
    unittest.main()


SCRIPTS = {"db:push": "prisma db push", "db:sync": "pnpm db:push", "test": "vitest run"}


class PackageScriptTest(unittest.TestCase):
    """A rule about a package script holds for every way to run it, and for what the script runs."""

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-pkg-"))
        os.makedirs(os.path.join(self.root, ".git"))
        with open(os.path.join(self.root, "package.json"), "w") as f:
            json.dump({"name": "app", "scripts": SCRIPTS}, f)

    def tearDown(self):
        shutil.rmtree(self.root)

    def matches(self, what, command, root=None):
        rec = store.new_record("rule", what)
        return enforce.action_matches(rec, "Bash", {"command": command}, [], root or self.root)

    def test_every_spelling_of_the_script(self):
        what = "Never run `pnpm db:push` here."
        for command in ("pnpm db:push", "pnpm run db:push", "npm run db:push", "yarn db:push", "bun run db:push",
                        "pnpm run-script db:push", "yarn run db:push", "pnpm --filter x db:push", "pnpm -r db:push",
                        "pnpm exec prisma db push", "pnpm dlx prisma db push", "npx prisma db push",
                        "npx --yes prisma db push", "yarn dlx prisma db push", "bunx prisma db push",
                        "./node_modules/.bin/prisma db push", "node_modules/.bin/prisma db push", "prisma db push",
                        "pnpm db:sync"):
            with self.subTest(command=command):
                self.assertTrue(self.matches(what, command))
        for command in ("pnpm db:pull", "pnpm test", "prisma db pull", "pnpm exec prisma migrate deploy",
                        "echo pnpm db:push", 'git commit -m "pnpm db:push"'):
            with self.subTest(command=command):
                self.assertFalse(self.matches(what, command))

    def test_a_rule_about_what_the_script_runs(self):
        what = "Never use `prisma db push` on the shared database"
        self.assertEqual(enforce.implied_commands(store.new_record("rule", what)), ["prisma db push"])
        for command in ("pnpm db:push", "npx prisma db push", "pnpm db:sync"):
            with self.subTest(command=command):
                self.assertTrue(self.matches(what, command))
        self.assertFalse(self.matches(what, "pnpm test"))

    def test_without_package_json(self):
        empty = os.path.realpath(tempfile.mkdtemp(prefix="nsit-nopkg-"))
        self.addCleanup(shutil.rmtree, empty)
        what = "Never run `pnpm db:push` here."
        self.assertTrue(self.matches(what, "pnpm db:push", empty))
        self.assertTrue(self.matches(what, "pnpm run db:push", empty))
        for command in ("prisma db push", "npx prisma db push", "pnpm db:sync", "pnpm install"):
            with self.subTest(command=command):
                self.assertFalse(self.matches(what, command, empty))

    def test_an_invalid_package_json_is_no_package_json(self):
        with open(os.path.join(self.root, "package.json"), "w") as f:
            f.write("{not json")
        self.assertTrue(self.matches("Never run `pnpm db:push` here.", "pnpm run db:push"))
        self.assertFalse(self.matches("Never run `pnpm db:push` here.", "prisma db push"))

    def test_enforced_on_lists_every_spelling(self):
        with open(os.path.join(self.root, "pnpm-lock.yaml"), "w") as f:
            f.write("lockfileVersion: '9.0'\n")
        rec = store.new_record("rule", "Never run `pnpm db:push` here.")
        self.assertEqual(enforce.enforced_on(rec, self.root),
                         "breaches are counted on: Bash `pnpm db:push`, `pnpm run db:push`, `prisma db push`, "
                         "`pnpm exec prisma db push`, `npx prisma db push` (from its what)")


class RefspecTest(unittest.TestCase):
    """A rule about a branch holds for every refspec whose destination is that branch."""

    def test_force_push_to_main(self):
        rec = store.new_record("rule", "Never force-push to main")
        for command in ("git push --force origin main", "git push -f origin main", "git push --force origin HEAD:main",
                        "git push origin +main", "git push -f origin main:main", "git push --force-with-lease origin main",
                        "git push --force-if-includes origin main", "git push origin +HEAD:main",
                        "git push --force origin refs/heads/main"):
            with self.subTest(command=command):
                self.assertTrue(enforce.action_matches(rec, "Bash", {"command": command}, []))
        for command in ("git push origin main", "git push --force origin feature", "git push origin feature:backup",
                        "git push --force origin main:backup", "git push origin +feature"):
            with self.subTest(command=command):
                self.assertFalse(enforce.action_matches(rec, "Bash", {"command": command}, []))


class WordsAfterTheCommandTest(unittest.TestCase):
    """The shell words after a backticked command belong to its pattern; filler and prepositions do not."""

    def test_push_to_main(self):
        rec = store.new_record("rule", "Never run `git push` to main")
        self.assertEqual(enforce.implied_commands(rec), ["git push main"])
        for command in ("git push origin main", "git push -u origin main", "git push origin HEAD:main"):
            with self.subTest(command=command):
                self.assertTrue(enforce.action_matches(rec, "Bash", {"command": command}, []))
        self.assertFalse(enforce.action_matches(rec, "Bash", {"command": "git push origin redesign/v2"}, []))

    def test_filler_and_paths_are_not_words_of_the_command(self):
        self.assertEqual(enforce.implied_commands(store.new_record("rule", "Never run `git stash` in this repo")),
                         ["git stash"])
        root = os.path.realpath(tempfile.mkdtemp(prefix="nsit-rmrf-"))
        self.addCleanup(shutil.rmtree, root)
        os.makedirs(os.path.join(root, "public"))
        rec = store.new_record("rule", "Never `rm -rf` anything under public/")
        self.assertEqual(enforce.implied_commands(rec), ["rm -rf"])  # as today
        self.assertEqual(enforce.implied_paths(rec, root), [])  # as today: a rule naming a command is about it


class ConditionTest(unittest.TestCase):
    """A rule with a condition holds only sometimes: it is reminded, not enforced, and says so."""

    def test_push_to_main_without_asking(self):
        import written
        what = "Never push to main without asking me"
        rec = store.new_record("rule", what)
        self.assertEqual(enforce.implied_commands(rec), [])
        self.assertEqual(rec["applies"]["tools"], [])
        self.assertEqual(enforce.condition(rec), "without asking me")
        self.assertTrue(written.qualified(what, tempfile.gettempdir()))
        self.assertTrue({"push", "main"} <= set(store.implied_tasks(rec)))
        self.assertFalse(enforce.action_matches(rec, "Bash", {"command": "git push origin main"}, []))
        self.assertEqual(enforce.enforced_on(rec),
                         "reminded on every prompt about push and main; not enforced automatically, the rule has a "
                         "condition ('without asking me')")

    def test_a_backticked_rule_with_a_condition(self):
        rec = store.new_record("rule", "Never run `git push` without asking me")
        self.assertEqual(enforce.implied_commands(rec), [])
        self.assertIn("not enforced automatically", enforce.enforced_on(rec))

    def test_blanket_rules_have_none(self):
        for what in ("Never force-push to main", "Never run `git stash` in this repo", "Never git push --force",
                     "Never run git log --after yesterday"):
            with self.subTest(what=what):
                self.assertEqual(enforce.condition(store.new_record("rule", what)), "")
