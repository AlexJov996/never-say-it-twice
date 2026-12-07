"""Checks that the plugin's manifest and hook config stay well-formed."""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVENTS = ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop"]


def load(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return json.load(f)


class SkeletonTest(unittest.TestCase):
    def test_manifest_points_at_folders(self):
        manifest = load(".claude-plugin/plugin.json")
        self.assertEqual(manifest["name"], "never-say-it-twice")
        for field in ("hooks", "commands", "skills"):
            self.assertTrue(os.path.exists(os.path.join(ROOT, manifest[field])), field)

    def test_hooks_has_one_entry_per_event(self):
        hooks = load("hooks/hooks.json")["hooks"]
        self.assertEqual(sorted(hooks), sorted(EVENTS))
        for event in EVENTS:
            self.assertIsInstance(hooks[event], list, event)


if __name__ == "__main__":
    unittest.main()
