"""Stop a rule being broken again: breaches are counted after the call, the second one turns the rule into a
block, and PreToolUse then denies the call with the rule's what, why and the person's words."""
import json
import os
import sys
import unittest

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
                        "bash -c 'git push --force'", "/usr/bin/git push --force", "git status; git push -f"):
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

    def test_never_rule(self):
        for what, never in (("Never git push --force", True), ("Don't edit dist/", True),
                            ("Do not run migrations on prod", True), ("Force-pushing is forbidden", True),
                            ("Use pnpm, not npm", False), ("Always run make check before pushing", False)):
            rec = store.new_record("rule", what)
            self.assertEqual(enforce.is_never_rule(rec), never, what)


if __name__ == "__main__":
    unittest.main()
