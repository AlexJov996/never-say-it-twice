"""Checks that the plugin's manifest and hook config stay well-formed."""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVENTS = ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "Stop"]


def load(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return json.load(f)


class SkeletonTest(unittest.TestCase):
    def test_manifest_points_at_folders(self):
        manifest = load(".claude-plugin/plugin.json")
        self.assertEqual(manifest["name"], "never-say-it-twice")
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        marketplace = os.path.join(os.path.dirname(ROOT), ".claude-plugin", "marketplace.json")
        if os.path.exists(marketplace):  # the repository's marketplace lists the same version
            with open(marketplace, encoding="utf-8") as f:
                listed = [p for p in json.load(f)["plugins"] if p["name"] == manifest["name"]]
            self.assertEqual([p.get("version") for p in listed], [manifest["version"]])
        for field in ("hooks", "commands", "skills", "agents"):
            if field in manifest:
                self.assertTrue(os.path.exists(os.path.join(ROOT, manifest[field])), field)
        self.assertIn("hooks", manifest)
        self.assertIn("commands", manifest)

    def test_hooks_has_one_entry_per_event(self):
        hooks = load("hooks/hooks.json")["hooks"]
        self.assertEqual(sorted(hooks), sorted(EVENTS))
        for event in EVENTS:
            self.assertIsInstance(hooks[event], list, event)
            for group in hooks[event]:
                for hook in group["hooks"]:
                    script = hook["command"].split("${CLAUDE_PLUGIN_ROOT}/", 1)[1].split('"', 1)[0]
                    self.assertTrue(os.path.isfile(os.path.join(ROOT, script)), hook["command"])


if __name__ == "__main__":
    unittest.main()
