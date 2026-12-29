"""Check the plugin's starter prompts, version and release histories."""
import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "plugins/qa-testing-toolkit/.codex-plugin/plugin.json"


def versions(filename):
    text = (ROOT / filename).read_text(encoding="utf-8")
    return re.findall(r"^#{2,3} (\d+\.\d+\.\d+)\b", text, re.MULTILINE)


class ReleaseMetadataTests(unittest.TestCase):
    def test_default_prompts(self):
        prompts = json.loads(MANIFEST.read_text(encoding="utf-8"))["interface"]["defaultPrompt"]
        self.assertIsInstance(prompts, list)
        self.assertEqual(len(prompts), 3, "保留三条默认提示词，超过三条会被 Codex 整组忽略")
        seen = set()
        for i, prompt in enumerate(prompts, 1):
            with self.subTest(prompt_number=i):
                self.assertIsInstance(prompt, str)
                self.assertLessEqual(len(prompt), 128, "默认提示词最多 128 个字符")
                normalized = " ".join(prompt.split()).casefold()
                self.assertTrue(normalized, "默认提示词不能为空")
                self.assertNotIn(normalized, seen, "默认提示词不能重复")
                seen.add(normalized)

    def test_current_version_and_readme_history(self):
        current = json.loads(MANIFEST.read_text(encoding="utf-8"))["version"]
        history = versions("CHANGELOG.md")
        self.assertGreaterEqual(len(history), 3)
        self.assertEqual(current, history[0])
        ordered = sorted(
            set(history), key=lambda v: tuple(map(int, v.split("."))), reverse=True
        )
        self.assertEqual(history, ordered)
        self.assertEqual(versions("README.md"), history[:3])
        self.assertIn("](CHANGELOG.md)", (ROOT / "README.md").read_text(encoding="utf-8"))
