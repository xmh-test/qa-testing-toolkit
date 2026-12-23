"""Synthetic V3 to V4 prechecks, reproducibility, Git provenance and joint fixtures."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_manual_v4 import GEN, read_input, snapshot, write

FIX = Path(__file__).parent / "fixtures/manual-v4"
EXPECTED = json.loads((FIX / "expected.json").read_text(encoding="utf-8"))
TOOL = GEN / "migrate_cases.py"


class MigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "input"
        shutil.copytree(FIX / "v3", self.root)
        self.module = self.root / EXPECTED["module"]
        self.pre = self.tmp / "before.json"
        self.out = self.tmp / "converted"

    def invoke(self, *args, source=None, success=True):
        run = subprocess.run([sys.executable, str(TOOL), str(source or self.module), "--root",
                              str(self.root), *map(str, args)], text=True, capture_output=True)
        doc = json.loads(run.stdout)
        self.assertEqual(run.returncode, 0 if success else 1, (run.stderr, doc["errors"]))
        self.assertIs(doc["ready"], success)
        return doc

    def test_S17_joint_samples_and_repeat(self):
        initial = snapshot(self.root)
        for k, path in enumerate((EXPECTED["module"], EXPECTED["without_summary"]["module"])):
            source = self.root / path
            pre = self.tmp / f"pre-{k}.json"
            plan = self.invoke("--report", pre, source=source)
            self.assertEqual(plan["total"], (3, 1)[k])
            self.assertEqual(plan["invalid"], 0)
            self.assertEqual(plan["input_ids"], sorted(plan["valid_ids"]))
            self.assertEqual(len(plan["materials"]), (2, 0)[k])
            gold = read_input(FIX / "v4" / path, FIX / "v4")
            changes = plan["id_changes"]
            self.assertEqual(changes, {r["case_id"]: f"TC-{plan['module_code']}-{i:04}"
                                       for i, r in enumerate(gold.cases, 1)})
            for n in (1, 2):
                dest = self.tmp / f"out-{k}-{n}"
                result = self.invoke("--output", dest, "--precheck", pre, source=source)
                self.assertEqual(result["content_differences"], [])
                self.assertEqual(result["read_back"], plan["total"])
                got = snapshot(dest / path)
                materialized = {f:a for f,(a,_) in got.items()}
                if n == 1:
                    baseline = materialized
                self.assertEqual(baseline, materialized)
                doc = read_input(dest / path, dest)
                self.assertEqual(doc.module_code, plan["module_code"])
                self.assertEqual(doc.last_case_no, plan["total"])
                self.assertEqual((doc.points, doc.metadata), (gold.points, gold.metadata))
                self.assertEqual(doc.cases, [dict(r, case_id=changes[r["case_id"]]) for r in gold.cases])
                if "source" in gold.linked:
                    self.assertEqual(doc.linked["source"].read_bytes(), gold.linked["source"].read_bytes())
                if "summary" in gold.linked:
                    text = gold.linked["summary"].read_text(encoding="utf-8")
                    for old, new in changes.items():
                        text = text.replace(old, new)
                    self.assertEqual(doc.linked["summary"].read_text(encoding="utf-8"), text)
                if k == 1:
                    self.assertNotIn("summary", doc.linked)
                    self.assertEqual(doc.points["FP-001"], "FP-001")
                    continue
                self.assertEqual(doc.report()["platforms"], EXPECTED["platforms"])
                self.assertEqual(list(c["case_id"] for c in doc.cases),
                                 [changes[i] for i in EXPECTED["ids_in_export_order"]])
                self.assertEqual(doc.cases[0]["steps"][0]["expected"], "列表显示名称\n编号可见")
                self.assertEqual(doc.cases[-1]["cleanup"], ["恢复隔离样本"])
                self.assertNotIn("tags", doc.cases[-1])
                self.assertNotIn("backend_required", doc.cases[1])
                checks = dict(desktop=lambda r: "desktop" in r["platforms"], mobile=lambda r: "mobile" in r["platforms"],
                              web=lambda r: "web" in r["platforms"], destructive=lambda r:r["destructive"],
                              backend_yes=lambda r:r.get("backend_required") is True,
                              backend_no=lambda r:r.get("backend_required") is False,
                              backend_unset=lambda r:"backend_required" not in r,
                              核心流程=lambda r:"核心流程" in r.get("tags", []), 冒烟=lambda r:"冒烟" in r.get("tags", []))
                for field, ids in EXPECTED["filters"].items():
                    self.assertEqual([r["case_id"] for r in doc.cases if checks[field](r)], [changes[i] for i in ids])
        self.assertEqual(snapshot(self.root), initial)

    def test_S17_errors_preserve_source_locations_and_unknown_fields(self):
        self.root = FIX.resolve() / "invalid"
        self.module = self.root / EXPECTED["module"]
        before = snapshot(self.root)
        result = self.invoke("--report", self.pre, success=False)
        self.assertEqual(result["invalid"], 4)
        self.assertEqual({r["field"] for r in result["errors"]}, set(EXPECTED["invalid"]["issue_fields"]))
        self.assertEqual(result["extensions"][0]["location"], "cases[3].legacy_extra")
        self.assertEqual(result["extensions"][0]["value"], "待核对")
        pair = next(e for e in result["errors"] if e["field"] == "steps/expected")
        self.assertEqual(pair["case_id"], "TC-FP002-001")
        self.assertIn("[2]", pair["reason"])
        self.assertIn("3. 丙可见", pair["value"]["expected"])
        self.assertTrue(all("location" in e and "value" in e and "file" in e for e in result["errors"]))
        self.invoke("--precheck", self.pre, "--output", self.out, success=False)
        self.assertFalse(self.out.exists())
        self.assertEqual(snapshot(self.root), before)

    def test_S17_guard_inputs_and_destination(self):
        self.invoke("--output", self.out, success=False)
        self.invoke("--report", self.pre)
        self.invoke("--report", self.pre, success=False)
        self.invoke("--report", self.module / "报告.json", success=False)
        self.invoke("--precheck", self.pre, "--output", self.module / "试转换", success=False)
        self.invoke("--precheck", self.pre, "--output", self.tmp, success=False)
        p = self.module / "已有依据.md"
        p.write_text(p.read_text() + "\n变更\n")
        bad = self.invoke("--precheck", self.pre, "--output", self.out, success=False)
        self.assertIn("重新预检", bad["errors"][0]["reason"])
        self.assertFalse(self.out.exists())
        write(self.module / "module.json", {"schema_version":"4.0"})
        bad = self.invoke(success=False)
        self.assertIn("旧版.json", bad["errors"][0]["reason"])
        self.assertIn("module.json", bad["errors"][0]["reason"])

    def test_S17_git_pin_and_name_conflict(self):
        source = self.module / "已有依据.md"
        source.write_text(source.read_text() + "\n| 编号 | 功能点 |\n| --- | --- |\n| FP-001 | 其他 |\n")
        self.assertIn("歧义", self.invoke(success=False)["errors"][0]["reason"])
        mapping = write(self.tmp / "names.json", {"FP-001":"查看记录"})
        def git(*args):
            return subprocess.check_output(["git", "-c", "user.name=QA", "-c", "user.email=qa@example.invalid",
                                            "-c", "commit.gpgsign=false", *args], cwd=self.root, text=True).strip()
        git("init", "-q", "-b", "qa-input")
        git("add", ".")
        git("commit", "-qm", "合成输入")
        args = ["--input-ref", "qa-input", "--point-names", mapping]
        info = self.invoke(*args, "--report", self.pre)
        self.assertEqual(info["source_commit"], git("rev-parse", "HEAD"))
        self.invoke(*args, "--precheck", self.pre, "--output", self.out)
        self.assertEqual(git("status", "--short"), "")
        source.write_text("新版本")
        self.assertIn("不一致", self.invoke(*args, success=False)["errors"][0]["reason"])
