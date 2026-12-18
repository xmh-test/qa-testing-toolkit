"""Keep the marketplace plugin version and the two release histories aligned."""
import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


def versions(filename):
    text = (ROOT / filename).read_text(encoding="utf-8")
    return re.findall(r"^#{2,3} (\d+\.\d+\.\d+)\b", text, re.MULTILINE)


class ReleaseMetadataTests(unittest.TestCase):
    def test_current_version_and_readme_history(self):
        manifest = ROOT / "plugins/qa-testing-toolkit/.codex-plugin/plugin.json"
        current = json.loads(manifest.read_text(encoding="utf-8"))["version"]
        history = versions("CHANGELOG.md")
        self.assertGreaterEqual(len(history), 3)
        self.assertEqual(current, history[0])
        ordered = sorted(
            set(history), key=lambda v: tuple(map(int, v.split("."))), reverse=True
        )
        self.assertEqual(history, ordered)
        self.assertEqual(versions("README.md"), history[:3])
        self.assertIn("](CHANGELOG.md)", (ROOT / "README.md").read_text(encoding="utf-8"))
