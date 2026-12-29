"""Step-level execution advice. Only synthetic cases in disposable V4 modules."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import test_manual_v4 as v4
from case_v4 import ValidationError, read_v4
from check_case_update import compare
from generate_cases import generate


def example():
    return dict(v4.sample(), backend_required=False, steps=[
        dict(action="打开记录列表", expected="显示记录\n名称可读", execution_methods=["frontend_component"]),
        dict(action="提交重名记录", expected="接口拒绝写入\n显示重名提示",
             execution_methods=["backend_api", "frontend_component"]),
        dict(action="重新进入列表", expected="仍只有原记录", execution_methods=[]),
        dict(action="打开原记录", expected="编号一致"),
    ])


class StepMethods(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.module = self.root / "示例/记录"
        self.cid = "TC-REC-0001"
        self.file = self.module / f"cases/FP-001/{self.cid}.json"
        self.summary = self.module / "记录_测试用例总结.md"
        self.xlsx = self.root / "示例.xlsx"

    def generate(self, *cases, **opts):
        return generate(self.root, "示例", "记录", cases, module_code="REC", **opts)

    def test_generate_preview_readers_and_case_union(self):
        row = example()
        data = v4.write(self.root / "input.json", row)
        cmd = (v4.GEN / "generate_cases.py", "--root", self.root, "--project", "示例",
               "--module", "记录", "--module-code", "REC", "--put", data)
        preview = json.loads(v4.run(*cmd, "--dry-run"))
        self.assertFalse(self.module.exists())
        self.assertEqual(preview, json.loads(v4.run(*cmd)))
        self.assertEqual(json.loads(self.file.read_text()), row)
        before = v4.snapshot(self.root)
        for path in (self.file, self.module):
            for script in (v4.CONTRACT, v4.REVIEW, v4.EXPORT):
                with self.subTest(path=path, script=script):
                    report = json.loads(v4.run(script, path, "--json"))
                    self.assertEqual(report["cases"], [row])
                    self.assertEqual(report["execution_method_steps"], {
                        self.cid: {"backend_api": [2], "frontend_component": [1, 2]}})
        review = v4.run(v4.REVIEW, self.module, "--details", "--summary", self.summary)
        self.assertIn("后端测试 否", review)
        self.assertIn("前端组件测试 · 步骤 1、2", review)
        self.assertIn("推荐执行方式 后端接口测试、前端组件测试", review)
        self.assertIn("推荐执行方式 未分析", review)
        self.assertIn("推荐执行方式 无需单独验证", review)
        summary = self.summary.read_text()
        self.assertIn("前端组件测试 1", summary)
        self.assertIn("后端接口测试 1", summary)
        self.assertIn("未分析 1 步 · 无需单独验证 1 步", summary)
        self.assertEqual(json.loads(v4.run(*cmd))["write"], [])
        self.assertEqual(before, v4.snapshot(self.root))

    def test_four_methods_excel_t_column_and_backend_independence(self):
        unit = v4.sample(2)
        unit["steps"][0]["execution_methods"] = ["backend_unit"]
        unit["steps"][1]["execution_methods"] = ["frontend_unit"]
        old = v4.sample(3)
        del old["backend_required"]
        self.generate(example(), unit, old)
        before = v4.snapshot(self.module)
        v4.run(v4.EXPORT, self.file, "-o", self.xlsx)
        rows = v4.V4Test.workbook(self.xlsx)
        self.assertEqual([row["后端测试"] for row in rows], ["否", "是", "未设置"])
        self.assertEqual(list(rows[0])[-4:], ["清理操作", "需求编号", "验收标准编号", "推荐执行方式"])
        self.assertEqual(rows[0]["推荐执行方式"], "1. 前端组件测试\n2. 后端接口测试、前端组件测试\n"
                         "3. 无需单独验证\n4. 未分析")
        self.assertIn("2. 接口拒绝写入\n显示重名提示\n3. 仍只有原记录", rows[0]["预期结果"])
        self.assertEqual(rows[1]["推荐执行方式"], "1. 后端单元测试\n2. 前端单元测试")
        self.assertEqual(rows[2]["推荐执行方式"], "1. 未分析\n2. 未分析")
        with ZipFile(self.xlsx) as archive:
            sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        for part in ("dimension", "autoFilter"):
            self.assertEqual(sheet.find("{*}" + part).get("ref"), "A1:T4")
        self.assertEqual(before, v4.snapshot(self.module))

    def test_reject_invalid_methods_before_any_write(self):
        self.generate(example())
        before = v4.snapshot(self.root)
        for methods in ("backend_api", None, {}, False, [None], [[]], [1], [" frontend_unit"],
                        ["manual"], ["integration"], ["e2e"], ["backend_api", "backend_api"]):
            for n in (1, 2):
                with self.subTest(methods=methods, existing=n == 1):
                    row = v4.sample(n)
                    row["steps"][1]["execution_methods"] = methods
                    with self.assertRaisesRegex(ValidationError, r"TC-REC-000\d.*steps\[1\].execution_methods"):
                        self.generate(row)
        with self.assertRaisesRegex(ValidationError, "execution_methods"):
            self.generate(dict(example(), execution_methods=["backend_api"]))
        self.assertEqual(before, v4.snapshot(self.root))

    def test_review_and_export_reject_bad_source_without_overwrite(self):
        self.generate(example())
        v4.run(v4.EXPORT, self.module, "-o", self.xlsx)
        row = example()
        row["steps"][2]["execution_methods"] = ["e2e"]
        v4.write(self.file, row)
        before = v4.snapshot(self.root)
        for script in (v4.REVIEW, v4.CONTRACT):
            result = subprocess.run([sys.executable, script, self.file, "--json"],
                                    text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("步骤 3", json.loads(result.stdout)["errors"][0])
        self.assertIn("e2e", v4.run(v4.EXPORT, self.module, "-o", self.xlsx, success=False))
        self.assertEqual(before, v4.snapshot(self.root))

    def test_insertion_deletion_and_reordering_follow_the_exact_pair(self):
        original = example()
        self.generate(original, v4.sample(2))
        other = self.file.with_name("TC-REC-0002.json")
        before = (other.read_bytes(), other.stat().st_mtime_ns)
        row = example()
        steps = row["steps"]
        row["steps"] = [steps[2], dict(action="刷新列表", expected="请求成功"), steps[1], steps[0]]
        for step in row["steps"]:
            step.pop("execution_methods", None)
        incoming = copy.deepcopy(row)
        plan = self.generate(row)
        self.assertEqual(incoming, row)
        saved = json.loads(self.file.read_text())["steps"]
        self.assertEqual(saved, [original["steps"][2], incoming["steps"][1],
                                 original["steps"][1], original["steps"][0]])
        self.assertIn("步骤 2", str(plan["warnings"]))
        self.assertEqual(self.generate(row)["write"], [])
        self.assertEqual(before, (other.read_bytes(), other.stat().st_mtime_ns))

    def test_changed_actions_and_results_never_inherit_stale_recommendations(self):
        self.generate(example())
        before = shutil.copytree(self.module, self.root / "before")
        row = example()
        row["steps"][0] = dict(action="查询记录列表", expected=row["steps"][0]["expected"])
        row["steps"][1] = dict(action="提交重名记录", expected="界面直接提示重名",
                               execution_methods=["frontend_component"])
        row["steps"][2]["expected"] = "显示两条记录"
        row["steps"][2].pop("execution_methods")
        plan = self.generate(row)
        self.assertEqual(read_v4(self.file).cases, [row])
        diff = compare(before, self.module, allow_field=["steps.execution_methods"])
        self.assertIn("字段超出范围 steps", str(diff["errors"]))
        self.assertEqual(diff["execution_method_changes"][self.cid], [
            {"step": 1, "before": ["frontend_component"], "after": None, "step_change": "changed"},
            {"step": 2, "before": ["backend_api", "frontend_component"], "after": ["frontend_component"],
             "step_change": "changed"},
            {"step": 3, "before": [], "after": None, "step_change": "changed"}])
        for result in (plan, diff):
            self.assertIn("步骤 1", str(result["warnings"]))
            self.assertIn("步骤 3", str(result["warnings"]))
            self.assertNotIn("步骤 4", str(result["warnings"]))

    def test_suggestions_on_added_removed_and_edited_steps(self):
        self.generate(v4.sample())
        old = shutil.copytree(self.module, self.root / "before")
        changed = v4.sample()
        changed["steps"][1] = dict(action="查看记录", expected="服务返回原编号，页面显示该编号",
                                   execution_methods=["backend_api", "frontend_component"])
        changed["steps"].append(dict(action="关闭详情", expected="回到列表", execution_methods=[]))
        self.generate(changed)
        result = compare(old, self.module, allow_field=["steps"])
        self.assertFalse(result["errors"])
        self.assertEqual(result["execution_method_changes"][self.cid], [
            {"step": 2, "before": None, "after": ["backend_api", "frontend_component"],
             "step_change": "changed"},
            {"step": 3, "before": None, "after": [], "step_change": "added"}])
        reverse = compare(self.module, old, allow_field=["steps.execution_methods"])
        self.assertTrue(reverse["errors"])
        self.assertEqual(reverse["execution_method_changes"][self.cid][-1],
                         {"step": 3, "before": [], "after": None, "step_change": "removed"})

    def test_method_only_scope_and_missing_to_empty_are_auditable(self):
        self.generate(v4.sample())
        before = shutil.copytree(self.module, self.root / "before")
        old_summary = self.summary.read_text()
        self.assertNotIn("推荐执行方式", old_summary)
        row = v4.sample()
        row["steps"][0]["execution_methods"] = []
        row["steps"][1]["execution_methods"] = ["frontend_unit"]
        self.generate(row)
        diff = json.loads(v4.run(v4.GEN / "check_case_update.py", before, self.module, "--json",
                                 "--allow-id", self.cid, "--allow-field", "steps.execution_methods"))
        self.assertFalse(diff["errors"])
        self.assertEqual(diff["execution_method_changes"][self.cid], [
            {"step": 1, "before": None, "after": []},
            {"step": 2, "before": None, "after": ["frontend_unit"]}])
        self.assertFalse(compare(before, self.module, allow_field=["steps"])["errors"])
        self.assertTrue(compare(before, self.module, allow_field=["priority"])["errors"])
        self.summary.write_text(old_summary)
        with self.assertRaisesRegex(ValidationError, "统计"):
            compare(before, self.module)

    def test_keep_foreign_extensions_and_allow_explicit_method_changes(self):
        row = example()
        self.generate(row)
        row["steps"][1]["extra"] = {"note": "保留"}
        v4.write(self.file, row)
        update = example()
        update["steps"][1]["execution_methods"] = []
        self.generate(update)
        row["steps"][1]["execution_methods"] = []
        self.assertEqual(read_v4(self.file).cases, [row])
        update["steps"][1]["extra"] = "错误改写"
        with self.assertRaisesRegex(ValidationError, "扩展"):
            self.generate(update)

    def test_duplicate_pairs_need_disambiguation_when_reordering(self):
        row = example()
        row["steps"].append(dict(row["steps"][0], execution_methods=[]))
        self.generate(row)
        before = v4.snapshot(self.module)
        row["steps"] = row["steps"][1:] + row["steps"][:1]
        implicit = copy.deepcopy(row)
        for step in implicit["steps"]:
            step.pop("execution_methods", None)
        with self.assertRaisesRegex(ValidationError, "归属"):
            self.generate(implicit)
        self.assertEqual(before, v4.snapshot(self.module))
        self.generate(row)
        self.assertEqual(json.loads(self.file.read_text()), row)

    def test_annotations_cannot_create_or_hide_a_new_identity(self):
        row = example()
        del row["case_id"]
        self.generate(row)
        before = shutil.copytree(self.module, self.root / "before")
        self.assertEqual(self.generate(row)["write"], [])
        row["steps"][1]["execution_methods"] = ["frontend_component"]
        with self.assertRaisesRegex(ValidationError, "case_id"):
            self.generate(row)
        self.generate(dict(row, case_id="TC-REC-0002"), delete=[self.cid])
        self.assertIn("疑似重新编号", str(compare(before, self.module)["errors"]))
