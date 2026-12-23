"""Interface, rejected inputs and safe workbook replacement."""
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from test_manual_v4 import GEN, CONTRACT, REVIEW, EXPORT, run, sample, snapshot, write
from generate_cases import generate


class ContractTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.module = self.root / "项目/记录"
        self.source = self.module / "cases/FP-001/TC-REC-0001.json"
        self.target = self.root / "汇总.xlsx"

    def test_five_commands_and_four_libraries(self):
        commands = {"generate_cases", "check_case_update", "test_case_contract",
                    "check_project", "read_review_feedback"}
        libraries = {"case_v4", "case_consistency", "case_numbers", "v4_summary"}
        self.assertEqual({p.stem for p in GEN.glob("*.py")}, commands | libraries)
        for p in GEN.glob("*.py"):
            self.assertEqual("__main__" in p.read_text(encoding="utf-8"), p.stem in commands)
            if p.stem in commands:
                help_text = run(p, "--help")
                for option in ("--compat", "--id-map", "--legacy-batches"):
                    self.assertNotIn(option, help_text)

    def test_removed_commands_no_longer_appear_in_active_instructions(self):
        removed = ("case_scope.py", "check_case_links.py", "legacy_v3.py", "migrate_cases.py",
                   "case_id_map.py", "renumber_cases.py", "--compat", "--id-map", "--legacy-batches")
        for page in GEN.parents[1].rglob("*.md"):
            text = page.read_text(encoding="utf-8")
            for name in removed:
                self.assertNotIn(name, text, msg=f"{page.name} still references {name}")

    def test_old_inputs_fail_for_all_readers_without_writes(self):
        fixture = Path(__file__).parent / "fixtures/manual-v4"
        old = fixture / "v4/示例项目/记录"
        inputs = [write(self.root / "v1.json", [sample()]),
                  write(self.root / "v2.json", dict(schema_version="2.0", cases=[sample()])),
                  fixture / "v3/示例项目/记录/旧版.json", old,
                  next((old / "cases").rglob("TC-*.json"))]
        before = snapshot(self.root)
        for path in inputs:
            self.assertTrue(path.exists())
            for tool in (CONTRACT, REVIEW, EXPORT):
                with self.subTest(path=path, tool=tool):
                    self.assertIn("V4", run(tool, path, "--json", success=False))
        self.assertEqual(before, snapshot(self.root))

    def test_missing_numbers_stop_update_and_feedback_without_writes(self):
        entry = write(self.module / "module.json", {"schema_version": "4.0"})
        write(self.source, sample())
        feedback = write(self.root / "review.json", dict(cases_path="项目/记录/module.json",
                         workflow_mode="case-review", project="项目", module="记录", comments=[]))
        before = snapshot(self.root)
        for cmd in ((GEN / "check_case_update.py", self.module, self.module),
                    (GEN / "read_review_feedback.py", "--feedback-file", feedback, "--cases", entry),
                    (GEN / "generate_cases.py", "--root", self.root, "--project", "项目",
                     "--module", "记录", "--put", self.source)):
            with self.subTest(cmd=cmd[0]):
                self.assertIn("module_code", run(*cmd, success=False))
        self.assertEqual(before, snapshot(self.root))

    def test_refuse_mixed_modules_and_unversioned_collections(self):
        for doc in ([sample()], dict(schema_version="3.0", cases=[sample()])):
            write(self.module / "先前批次.json", doc)
            before = snapshot(self.root)
            with self.assertRaisesRegex(ValueError, "旧格式"):
                generate(self.root, "项目", "记录", [sample()], module_code="REC")
            self.assertEqual(before, snapshot(self.root))

    def test_reject_deprecated_fields_and_old_ids(self):
        generate(self.root, "项目", "记录", [sample()], module_code="REC")
        for key in ("directory", "functional_module", "old_case_id", "original_case_id", "legacy_case_id"):
            write(self.source, dict(sample(), **{key:"legacy"}))
            self.assertIn(key, run(CONTRACT, self.module, success=False))
        self.source.unlink()
        wrong = "TC-FP001-001"
        write(self.source.with_name(wrong + ".json"), dict(sample(), case_id=wrong))
        for tool in (CONTRACT, REVIEW, EXPORT):
            self.assertIn(wrong, run(tool, self.module, "--json", success=False))

    def test_duplicate_json_keys(self):
        generate(self.root, "项目", "记录", [sample()], module_code="REC")
        for path in (self.source, self.module / "module.json"):
            raw = path.read_text()
            path.write_text('{"title":"a", "title":"b",' + raw[1:])
            self.assertIn("重复字段", run(REVIEW, path, success=False))
            path.write_text(raw)

    def test_p3_style_all_priorities_special_characters(self):
        rows = [dict(sample(i+1), priority=f"P{i}") for i in range(4)]
        rows[0]["steps"][0]["expected"] = '换行\r\n字符 & < > "'
        generate(self.root, "项目", "记录", rows, module_code="REC")
        run(EXPORT, self.module, "-o", self.target)
        ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        with ZipFile(self.target) as archive:
            sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            styles = ET.fromstring(archive.read("xl/styles.xml"))
        for i in range(4):
            cell = sheet.find(f'.//s:c[@r="H{i+2}"]', ns)
            self.assertEqual("".join(cell.itertext()), f"P{i}")
        style = styles.find("s:cellXfs", ns)[int(cell.attrib["s"])]
        fill = styles.find("s:fills", ns)[int(style.attrib["fillId"])]
        self.assertEqual(fill.find("s:patternFill/s:fgColor", ns).attrib["rgb"], "FFE7E6E6")

    def test_failures_preserve_existing_file_and_source(self):
        generate(self.root, "项目", "记录", [sample()], module_code="REC")
        self.target.write_bytes(b"existing workbook")
        before = snapshot(self.root)
        run(EXPORT, self.source, "-o", self.source, success=False)
        self.assertEqual(snapshot(self.root), before)
        for invalid in ("", "坏字符\x01", "长" * 32768):
            write(self.source, dict(sample(), title=invalid))
            before = snapshot(self.root)
            run(EXPORT, self.source, "-o", self.target, success=False)
            self.assertEqual(snapshot(self.root), before)
