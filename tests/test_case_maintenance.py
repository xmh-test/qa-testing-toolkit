"""Read-only inventory, incremental checks and single-case review threads."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from test_manual_v4 import GEN, read_input, run, sample, snapshot, write
from check_project import discover
from check_case_update import compare
from generate_cases import generate
from read_review_feedback import analyze, feedback_path


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.module = self.root / "项目/记录"
        self.cid = sample()["case_id"]
        generate(self.root, "项目", "记录", [sample()], module_code="REC")
        self.data = read_input(self.module)

    def test_inventory_filters_wrap_and_duplicate_entry(self):
        wrapped = self.root / "4-test_cases"
        wrapped.mkdir()
        shutil.move(str(self.module.parent), wrapped)
        result = json.loads(run(GEN / "check_project.py", "--scan", "--root", self.root,
                                "--project", "项目", "--module", "记录", "--platform", "desktop"))
        row, = result["modules"]
        self.assertEqual(row["current"], "4-test_cases/项目/记录/module.json")
        self.assertEqual(row["platforms"], ["desktop", "mobile"])
        self.assertEqual((row["count"], row["module_code"], row["last_case_no"]), (1, "REC", 1))
        self.assertFalse(discover(self.root, platform="api")["modules"])
        shutil.copytree(wrapped / "项目", self.module.parent)
        ambiguous = discover(self.root)
        self.assertIn("多个入口", str(ambiguous["errors"]))
        self.assertEqual(ambiguous["modules"], [])

    def test_scan_rejects_old_or_incomplete_modules(self):
        old = self.root / "项目/档案"
        write(old / "用例_20261030.json", dict(schema_version="3.0", cases=[sample()]))
        before = snapshot(self.root)
        scan = discover(self.root)
        self.assertIn("旧格式", str(scan["errors"]))
        self.assertEqual([row["module"] for row in scan["modules"]], ["记录"])
        self.assertEqual(discover(self.root, module="记录")["errors"], [])
        self.assertEqual(before, snapshot(self.root))
        (old / "cases").mkdir()
        self.assertIn("缺少 module.json", str(discover(self.root)["errors"]))

    def test_scan_flags_duplicate_fields(self):
        (self.module / "module.json").write_text('{"module_code":"REC","module_code":"ALT"}')
        self.assertIn("重复字段", str(discover(self.root)["errors"]))

    def test_scope_metadata_and_summary(self):
        before = shutil.copytree(self.module, self.root / "before/项目/记录")
        generate(self.root, "项目", "记录", [dict(sample(), priority="P2")], source="用户描述")
        diff = compare(before, self.module, allow_id=[self.cid], allow_field=["steps"])
        self.assertIn("priority", str(diff["errors"]))
        self.assertEqual(diff["metadata"], ["source"])
        self.assertTrue(diff["summary_checked"])
        summary = read_input(self.module).linked["summary"]
        summary.write_text(summary.read_text().replace("P2 1", "P2 0"))
        with self.assertRaisesRegex(ValueError, "统计"):
            compare(before, self.module)

    def test_changed_id_detected_even_when_next_number_is_valid(self):
        before = shutil.copytree(self.module, self.root / "before/项目/记录")
        generate(self.root, "项目", "记录", [dict(sample(), case_id="TC-REC-0002")], delete=[self.cid])
        self.assertIn("疑似重新编号", str(compare(before, self.module)["errors"]))

    def feedback(self, sha="a"*40):
        comment=dict(case_id=self.cid,field="steps[0].expected",text="请核对",quote=json.dumps(self.data.cases[0]["steps"][0]["expected"]),
                     created_at="now",target_commit_sha=sha,author="synthetic",replies=[{"author":"other","text":"回复"}])
        return dict(schema_version="1.0",project="项目",module="记录",cases_path="项目/记录/module.json",
                    workflow_mode="case-review",feedback_version=4,candidate_commit_sha=sha,
                    case_reviews=[dict(case_id=self.cid,status="pending")],
                    comments=[dict(comment,id=1,status="resolved",blocking=0,anchor_outdated=0),
                              dict(comment,id=2,status="open",blocking=0,anchor_outdated=1),
                              dict(comment,id=3,status="open",blocking=1,anchor_outdated=0)])

    def test_threads_after_undo(self):
        fb=self.feedback()
        group=analyze(self.data,fb,"a"*40)["groups"][0]
        self.assertEqual(group["review"]["status"],"pending")
        self.assertEqual([t["id"] for t in group["comments"]],[3,2])
        self.assertEqual(group["comments"][0]["replies"][0]["text"],"回复")
        self.assertIn("锚点",group["comments"][1]["verification"])
        self.assertEqual(analyze(self.data,fb,status="resolved")["groups"][0]["comments"][0]["id"],1)
        self.assertFalse(analyze(self.data,fb,case_ids=["other"])["groups"])
        self.assertTrue(analyze(self.data,fb,"b"*40)["warnings"])
        self.data.cases[0]["steps"][0]["expected"]="1. changed"
        self.assertIn("变化",analyze(self.data,fb,"a"*40)["groups"][0]["comments"][0]["verification"])
        with self.assertRaises(ValueError):
            analyze(self.data,fb,cases_path="另一个.json")
        with self.assertRaises(ValueError):
            feedback_path("../bad.json")

    def test_feedback_only_uses_module_numbered_ids(self):
        for key in ("comments", "case_reviews"):
            feedback = self.feedback()
            feedback[key][0]["case_id"] = "TC-FP001-001"
            with self.assertRaisesRegex(ValueError, "TC-REC-"):
                analyze(self.data, feedback)
        feedback = self.feedback()
        feedback["comments"][2]["case_id"] = "TC-REC-0002"
        missing = analyze(self.data, feedback)["groups"][0]
        self.assertEqual(missing["comments"][0]["verification"], "目标用例不存在")
        self.assertEqual(feedback_path("4-test_cases/项目/记录/module.json"),
                         "4-test_cases/项目/记录/review.json")
        for path in ("项目/记录/旧版.json", "项目/记录/批次/module.json"):
            with self.assertRaises(ValueError):
                feedback_path(path)
