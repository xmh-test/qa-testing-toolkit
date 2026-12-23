"""Material checks are shared by module validation, review and discovery."""
import json
from pathlib import Path
import tempfile
import unittest

from test_manual_v4 import CONTRACT, GEN, REVIEW, read_input, run, sample, snapshot, write
from generate_cases import generate


class LinksTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        generate(self.root, "项目", "记录", [sample()], module_code="REC")
        self.module = self.root / "项目/记录"
        self.entry = self.module / "module.json"
        self.summary = read_input(self.entry).linked["summary"]

    def update(self, **fields):
        doc = json.loads(self.entry.read_text())
        doc["metadata"].update(fields)
        write(self.entry, doc)

    def test_resolve_unique_root_and_local_relative_links(self):
        source = self.root / "需求.md"
        source.write_text("说明")
        for ref in ("需求.md", "../../需求.md", "需求.md；参考补充说明"):
            self.update(source=ref)
            before = snapshot(self.root)
            for tool in (CONTRACT, REVIEW):
                result = json.loads(run(tool, self.entry, "--links", "--json", "--root", self.root))
                self.assertEqual(result["materials"], {"source": str(source), "summary": str(self.summary)})
            self.assertEqual(snapshot(self.root), before)
        scan = json.loads(run(GEN / "check_project.py", "--scan", "--root", self.root))
        self.assertEqual(scan["modules"][0]["materials"]["source"], "需求.md")

    def test_no_implicit_lookup_or_fetch(self):
        (self.module / "需求.md").write_text("无关材料")
        for value in ("用户描述", "https://example.invalid/a.md", None, ""):
            self.update(source=value)
            self.assertEqual(read_input(self.module).linked, {"summary":self.summary})
        self.update(source="./未提供.md")
        result = read_input(self.module)
        self.assertNotIn("source", result.linked)
        self.assertIn("未找到", str(result.warnings))

    def test_reject_escape_ambiguous_or_indirect_targets(self):
        (self.module / "需求.md").write_text("说明")
        (self.root / "需求.md").write_text("另一份")
        for ref in ("../../../越界.md", "/绝对路径.md", ".git/config",
                    "需求.md", "./" + self.summary.name, "C:/本机.md", "./嵌套/引用.md"):
            if "嵌套" in ref:
                (self.module / "嵌套/.git").mkdir(parents=True)
            self.update(source=ref)
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                read_input(self.module, self.root)

    def test_single_case_cannot_claim_module_materials(self):
        case = next(self.module.glob("cases/*/TC-*.json"))
        self.assertIn("整个模块", run(CONTRACT, case, "--links", success=False))

    def test_require_markdown_text(self):
        for name, data in (("总结.txt", b"ok"), ("总结.md", b"a\x00"), ("总结.md", b"\xff")):
            (self.module / name).write_bytes(data)
            self.update(artifacts={"summary":"./" + name})
            with self.subTest(name=name, data=data), self.assertRaisesRegex(ValueError, "summary"):
                read_input(self.module)
