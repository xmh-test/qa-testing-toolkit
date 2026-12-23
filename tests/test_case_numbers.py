"""Numbered V4 input, ownership, allocation and cross-skill regression checks."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_manual_v4 import GEN, CONTRACT, EXPORT, REVIEW, read_input, run, sample, snapshot, write
from case_v4 import json_file
from generate_cases import generate


def draft(index, fp="FP-001"):
    row = sample(index, fp)
    del row["case_id"]
    return row


class NumberTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "source"
        self.root.mkdir()
        self.project = self.root / "示例"
        self.folder = self.project / "记录"
        self.entry = self.folder / "module.json"

    def apply(self, rows=(), **opts):
        return generate(self.root, "示例", "记录", rows, **opts)

    def test_S01_S02_module_grammar_and_missing_numbers(self):
        write(self.entry, dict(schema_version="4.0"))
        p = write(self.folder / "cases/FP-001/TC-REC-0001.json", sample())
        before = snapshot(self.root)
        for opts in ({}, {"module_code":"REC"}):
            with self.assertRaisesRegex(ValueError, "module_code"):
                self.apply([draft(2)], **opts)
        self.assertEqual(snapshot(self.root), before)
        for bad in (dict(module_code="REC"), dict(last_case_no=2), dict(metadata={"module_code":"REC"}),
                    *(dict(module_code="REC", last_case_no=n) for n in (True,-1,1.0,"1",None)),
                    *(dict(module_code=c, last_case_no=1) for c in ("AA","AB1","abc","ABCDEFGHI"," 模块","A_B",None))):
            write(self.entry, dict(schema_version="4.0", **bad))
            for path in (self.entry,p):
                with self.assertRaises(ValueError, msg=bad):
                    read_input(path)

    def test_S03_project_recommendation_and_ownership(self):
        from check_project import check
        reg = write(self.tmp / "registry.json", dict(project="示例", input_branch="main", reserved_codes=["ZZZ"],
                    modules={"历史":{"module_code":"OLD","last_case_no":30}}))
        preview = self.apply([draft(1)], dry_run=True)
        self.assertFalse(self.project.exists())
        self.assertRegex(preview["module_code"], "^[A-Z]{3,8}$")
        self.assertTrue(preview["warnings"])
        for code in ("ZZZ","OLD"):
            with self.assertRaisesRegex(ValueError, code):
                self.apply([draft(1)], module_code=code, registry=reg)
        self.assertEqual(preview, self.apply([draft(1)]))
        code = preview["module_code"]
        with self.assertRaisesRegex(ValueError, "编码"):
            self.apply(module_code="ALT")
        with self.assertRaisesRegex(ValueError, "记录.*其他"):
            generate(self.root, "示例", "其他", [draft(1)], module_code=code)
        generate(self.root, "独立", "其他", [draft(1)], module_code=code)
        self.assertTrue(check(self.root / "独立"))
        other = generate(self.root, "示例", "其他", [draft(1)])
        self.assertNotEqual(other["module_code"], code)
        self.assertEqual(len(check(self.project, registry=reg)["modules"]), 2)

    def test_S04_S06_sequence_replay_and_advance(self):
        first = [draft(1, "FP-100"), draft(2, "FP-2"), draft(3)]
        plan = self.apply(first, module_code="REC")
        self.assertEqual(plan["ids"], ["TC-REC-0001", "TC-REC-0002", "TC-REC-0003"])
        before = snapshot(self.project)
        self.assertEqual(self.apply(first)["write"], [])
        self.assertEqual(before, snapshot(self.project))
        self.apply(delete=["TC-REC-0003"])
        self.assertEqual(json_file(self.entry)["last_case_no"], 3)
        for n in (3, 8):
            with self.assertRaises(ValueError):
                self.apply([dict(draft(4), case_id=f"TC-REC-{n:04}")])
        self.assertIn("TC-REC-0004", self.apply([draft(4)])["ids"])
        write(self.entry, dict(json_file(self.entry), last_case_no=9999))
        previous = shutil.copytree(self.project, self.tmp / "old" / "示例")
        write(self.entry, dict(json_file(self.entry), last_case_no=4))
        from check_case_update import compare
        self.assertIn("回退", str(compare(previous / "记录", self.folder)["errors"]))
        self.assertEqual(self.apply([draft(5)], history=[previous / "记录"])["last_case_no"], 10000)
        self.assertTrue((self.folder / "cases/FP-001/TC-REC-10000.json").is_file())
        self.assertFalse(compare(previous / "记录", self.folder)["errors"])
        self.apply(delete=["TC-REC-10000"])
        write(self.entry, dict(json_file(self.entry), last_case_no=4))
        with self.assertRaisesRegex(ValueError, "已删除"):
            read_input(self.folder)

    def test_S05_S07_explicit_moves_and_extensions(self):
        self.apply([draft(1), draft(2)], module_code="REC")
        path = self.folder / "cases/FP-001/TC-REC-0001.json"
        doc = dict(json_file(self.entry), external={"count":2})
        write(self.entry, doc)
        row = dict(json_file(path), extra={"data":[1,2]})
        row["steps"][1]["assertion"] = {"label":"原值"}
        write(path, row)
        changed = dict(draft(1), case_id=row["case_id"], priority="P2")
        self.apply([changed])
        expected = dict(row, priority="P2")
        self.assertEqual(json_file(path), expected)
        self.assertEqual(self.apply([changed])["write"], [])
        self.apply([dict(changed, steps=list(reversed(changed["steps"])))])
        self.assertEqual(json_file(path)["steps"], list(reversed(expected["steps"])))
        self.apply([changed])
        self.assertEqual(json_file(path), expected)
        self.assertEqual(self.apply([dict(draft(1), priority="P2")])["write"], [])
        with self.assertRaisesRegex(ValueError, "扩展"):
            self.apply([dict(changed, extra={})])
        with self.assertRaisesRegex(ValueError, "隐式"):
            self.apply([dict(changed, functional_point_id="FP-009")])
        md = read_input(self.folder).linked["summary"]
        md.write_text("[原链接](./cases/FP-001/TC-REC-0001.json#验收)\n" + md.read_text())
        cmd = [GEN/"generate_cases.py", "--root", self.root, "--project", "示例", "--module", "记录",
               "--point", "FP-001=旧", "--point", "FP-009=新", "--move", "TC-REC-0001=FP-009"]
        run(*cmd)
        moved = self.folder / "cases/FP-009_新/TC-REC-0001.json"
        self.assertFalse(path.exists())
        self.assertEqual(json_file(moved), dict(expected, functional_point_id="FP-009"))
        self.assertEqual(doc, json_file(self.entry))
        summary = read_input(self.folder).linked["summary"].read_text()
        self.assertIn("[原链接](./cases/FP-009_新/TC-REC-0001.json#验收)", summary)
        self.assertIn("FP-009 | TC-REC-0001", summary)
        self.assertNotIn("FP-001 | TC-REC-0001", summary)
        self.assertEqual(json.loads(run(*cmd))["write"], [])

    def test_S08_S09_complete_validation(self):
        from case_v4 import CaseSet, collect
        self.apply([draft(1, "FP-003"), draft(2, "FP-8")], module_code="REC")
        path = self.folder / "cases/FP-003/TC-REC-0001.json"
        good = json_file(path)
        self.assertEqual(read_input(path).cases, [good])
        path.unlink()
        for cid in ("TC-REC-0000", "TC-REC-00001", "TC-REC-1", "TC-rec-0001", "tc-REC-0001",
                    "TC-OFF-0001", "TC-REC-0003", "TC-REC-０００１", "TC-REC-10000"):
            wrong = write(path.with_name(cid+".json"), dict(good, case_id=cid))
            for obj in (wrong, self.entry):
                with self.assertRaises(ValueError, msg=cid):
                    read_input(obj)
            wrong.unlink()
        write(path, dict(good, functional_point_id="FP-8"))
        with self.assertRaisesRegex(ValueError, "目录"):
            read_input(path)
        write(path, dict(good, case_id="TC-REC-0002"))
        with self.assertRaisesRegex(ValueError, "文件名"):
            read_input(path)
        write(path, good)
        write(self.folder / "cases/FP-8/TC-REC-0001.json", dict(good, functional_point_id="FP-8"))
        with self.assertRaisesRegex(ValueError, "重复"):
            read_input(self.entry)
        for alt in ("ALPHA","e\u0301"):
            first = "alpha" if alt == "ALPHA" else "é"
            pairs = [(Path("cases/FP-003") / first / path.name, good),
                     (Path("cases/FP-003") / alt / "TC-REC-0002.json", dict(good, case_id="TC-REC-0002"))]
            with self.assertRaisesRegex(ValueError, "规范化"):
                collect(pairs, self.folder, CaseSet.from_entry(json_file(self.entry), self.entry))

    def test_S10_history_rename_retirement_and_aliases(self):
        from check_project import check
        self.apply([draft(1), draft(2)], module_code="REC")
        history = shutil.copytree(self.project, self.tmp / "before/示例")
        self.folder.rename(self.project / "改名")
        with self.assertRaisesRegex(ValueError, "历史编码"):
            check(self.project, history=[history])
        self.assertTrue(check(self.project, history=[history], rename=["记录=改名"]))
        plan = generate(self.root, "示例", "改名", [draft(3)])
        self.assertEqual((plan["module_code"], plan["last_case_no"]), ("REC", 3))
        shutil.copytree(self.project / "改名", self.folder)
        with self.assertRaisesRegex(ValueError, "用例 ID"):
            check(self.project)
        shutil.rmtree(self.project / "改名")
        self.apply(delete=["TC-REC-0002"])
        before = shutil.copytree(self.project, self.tmp / "deleted/示例")
        summary = read_input(self.folder).linked["summary"]
        summary.write_text("自定义总结\n", encoding="utf-8")
        shutil.copy2(history / "记录/cases/FP-001/TC-REC-0002.json", self.folder / "cases/FP-001/")
        with self.assertRaisesRegex(ValueError, "复用"):
            check(self.project, history=[before])
        shutil.rmtree(self.folder)
        with self.assertRaisesRegex(ValueError, "记录.*重用"):
            generate(self.root, "示例", "重用", [draft(1)], module_code="REC", project_history=[history])

    def test_S12_S13_three_readers_and_xlsx(self):
        from test_manual_v4 import V4Test
        self.apply([draft(1,"FP-10"),draft(2,"FP-2")], module_code="REC")
        write(self.entry, dict(json_file(self.entry), last_case_no=9998))
        self.apply([draft(3,"FP-2"), draft(4,"FP-2")])
        expected = ["TC-REC-0002", "TC-REC-9999", "TC-REC-10000", "TC-REC-0001"]
        before = snapshot(self.project)
        views = [json.loads(run(tool, self.folder, "--json")) for tool in (CONTRACT, REVIEW, EXPORT)]
        self.assertEqual(views[0], views[1])
        self.assertEqual(views[1], views[2])
        self.assertEqual([r["case_id"] for r in views[0]["cases"]], expected)
        self.assertEqual(views[0]["last_case_no"], 10000)
        self.assertEqual(views[0]["module_code"], "REC")
        output = self.tmp / "cases.xlsx"
        run(EXPORT, self.folder, "-o", output)
        rows = V4Test.workbook(output)
        self.assertTrue(all(len(row) == 19 for row in rows))
        self.assertEqual([row["用例ID"] for row in rows], expected)
        self.assertTrue(all(row["操作步骤"] == "1. 打开列表\n2. 查看记录" for row in rows))
        self.assertTrue(all(row["预期结果"] == "1. 显示记录\n名称可读\n2. 编号一致" for row in rows))
        self.assertEqual(before, snapshot(self.project))

    def test_S17_parallel_command_fails_for_independent_additions(self):
        self.apply([draft(1)], module_code="REC")
        base = shutil.copytree(self.project, self.tmp / "base/示例")
        latest = shutil.copytree(self.project, self.tmp / "latest/示例")
        generate(latest.parent, "示例", "记录", [draft(2)])
        cmd = [sys.executable, str(GEN / "check_project.py"), "--project", str(self.project),
               "--base", str(base), "--main", str(latest)]
        self.assertTrue(json.loads(subprocess.check_output(cmd))["parallel"])
        self.apply([draft(3, "FP-2")])
        before = snapshot(self.tmp)
        proc = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("TC-REC-0002", json.loads(proc.stdout)["error"])
        self.assertEqual(snapshot(self.tmp), before)
        generate(latest.parent, "示例", "记录", delete=["TC-REC-0002"])
        proc = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("同时推进", json.loads(proc.stdout)["error"])

    def test_S16_flutter_literal_tags_and_historical_attempts(self):
        import re
        flutter = GEN.parents[1] / "test-flutter-integration"
        guide = (flutter / "references/platform-source-mapping.md").read_text(encoding="utf-8")
        dart = guide.split("```dart")[1].split("```")[0]
        self.assertIn("acm-cases-path: test_cases/样例/回执/module.json", dart)
        current, = re.findall(r"tags:\s*\['acm-case-([^']+)'\]", dart)
        plan = generate(self.root, "样例", "回执", [draft(1)], module_code="RCP")
        self.assertEqual(plan["ids"], [current])
        self.assertEqual(re.findall(r"acmCheck\('(E\d+)'", dart), ["E01", "E02"])
        old = "TC-FP001-001"
        self.assertNotIn("acm-case-" + old, guide)
        ids = [old, current, "TC-RCP-10000"]
        cases = [dict(case_id=cid, title="合成场景", module="回执") for cid in ids]
        attempts = [dict(case_id=cid, status="passed", started=True, platform="desktop",
                         description=f"证据{i}") for i,cid in enumerate(ids)]
        data = write(self.tmp / "reports/input.json", dict(schema_version=1, platforms=["desktop"],
                                                          cases=cases, attempts=attempts))
        html = data.with_name("results.html")
        subprocess.run([sys.executable, str(flutter/"scripts/render_html.py"), "--input", str(data),
                        "--output", str(html)], cwd=self.tmp, capture_output=True, check=True)
        sections = html.read_text(encoding="utf-8").split('<details class="case">')[1:]
        self.assertEqual(len(sections), 3)
        for i, section in enumerate(sections):
            self.assertIn(ids[i], section)
            self.assertEqual(re.findall(r"证据\d+", section), [f"证据{i}"])

    def test_S18_rollback_and_registered_floor(self):
        from unittest.mock import patch
        import generate_cases
        self.apply([draft(1), draft(2)], module_code="REC")
        reg = write(self.tmp / "registry.json", dict(project="示例", input_branch="main",
                    modules={"记录":{"module_code":"REC","last_case_no":120}}))
        before = snapshot(self.project)
        original = generate_cases.atomic
        def fail(path, data):
            if path.name == "TC-REC-0121.json":
                raise OSError("模拟写入失败")
            original(path, data)
        with patch.object(generate_cases, "atomic", fail):
            with self.assertRaisesRegex(OSError, "模拟"):
                self.apply([draft(3)], registry=reg)
        self.assertEqual({k:v for k,(v,_) in snapshot(self.project).items()},
                         {k:v for k,(v,_) in before.items()})
        self.assertEqual(self.apply([draft(3)], registry=reg)["last_case_no"], 121)
        self.assertFalse(self.apply([draft(3)], registry=reg)["write"])
        from check_project import discover
        result = discover(self.root, project="示例", module="记录")
        self.assertFalse(result["errors"])
        self.assertEqual(result["modules"][0]["module_code"], "REC")
        self.assertEqual(result["modules"][0]["last_case_no"], 121)
