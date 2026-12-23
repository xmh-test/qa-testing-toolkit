"""Exercise unclassified V4 leaves through the public plugin commands."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from test_manual_v4 import CONTRACT, EXPORT, GEN, REVIEW, read_input, run, sample, snapshot, write


def draft(i, fp=None):
    row = sample(i)
    del row["case_id"]
    if fp is None:
        del row["functional_point_id"]
    else:
        row["functional_point_id"] = fp
    return row


class FlatV4Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.root = self.tmp / "source"
        self.root.mkdir()
        self.module = self.root / "示例项目/冒烟"
        self.entry = self.module / "module.json"
        self.cases = self.module / "cases"
        self.first = self.cases / "TC-SMK-0001.json"
        self.generate = [GEN / "generate_cases.py", "--root", self.root, "--project", "示例项目",
                         "--module", "冒烟", "--module-code", "SMK"]

    def put(self, rows, *extra):
        return json.loads(run(*self.generate, "--put", write(self.tmp / "draft.json", rows), *extra))

    def workbook(self, source):
        from test_manual_v4 import V4Test
        output = self.tmp / "out.xlsx"
        run(EXPORT, source, "-o", output)
        return V4Test.workbook(output)

    def test_no_points(self):
        rows = [draft(1), draft(2)]
        self.put(rows)
        data = read_input(self.entry)
        self.assertEqual(data.points, {})
        self.assertEqual(set(self.cases.iterdir()), {self.first, self.cases / "TC-SMK-0002.json"})
        self.assertEqual(json.loads(self.first.read_text()), dict(rows[0], case_id="TC-SMK-0001"))
        summary = data.linked["summary"]
        text = summary.read_text(encoding="utf-8")
        self.assertIn("用例总数 2 · 功能点 0", text)
        self.assertNotIn("## 功能点", text)
        self.assertIn("| 用例 ID | 需求编号 | 验收标准编号 |\n| --- | --- | --- |\n| TC-SMK-0001 |", text)
        self.assertEqual(text.count("功能点"), 1)
        for line in text.splitlines():
            if line.startswith("|"):
                self.assertEqual(line.count("|"), 4)
        run(CONTRACT, self.entry, "--summary", summary)
        before = snapshot(self.module)
        for tool in (CONTRACT, REVIEW, EXPORT):
            self.assertEqual(json.loads(run(tool, self.first, "--json"))["cases"], data.cases[:1])
            self.assertEqual(json.loads(run(tool, self.entry, "--json"))["cases"], data.cases)
        exported = self.workbook(self.first)
        self.assertEqual([r["用例ID"] for r in exported], list(data.paths))
        for row in exported:
            self.assertEqual(len(row), 19)
            self.assertEqual((row["功能点编号"], row["功能点名称"]), ("", ""))
        self.assertFalse(self.put(rows)["write"])
        for item in (draft(3), data.cases[0]):
            incoming = write(self.tmp/"bad.json", dict(item, old_case_id="TC-OLD-1"))
            self.assertIn("当前编号", run(*self.generate, "--put", incoming, success=False))
        self.assertEqual(before, snapshot(self.module))

    def test_mixed_and_natural_order(self):
        self.put([draft(1), draft(2,"FP-10"), draft(3,"FP-2")], "--point", "FP-2=查看")
        doc = json.loads(self.entry.read_text())
        write(self.entry, dict(doc, last_case_no=9998))
        self.put([draft(4), draft(5)])
        data = read_input(self.module)
        self.assertEqual(data.points, {"FP-2":"FP-2_查看", "FP-10":"FP-10"})
        ids = [f"TC-SMK-{i:04}" for i in (3, 2, 1, 9999, 10000)]
        self.assertEqual([r["case_id"] for r in data.cases], ids)
        text = data.linked["summary"].read_text()
        self.assertIn("用例总数 5 · 功能点 2", text)
        self.assertIn("| 功能点 | 用例 ID | 需求编号 | 验收标准编号 |\n| --- | --- | --- | --- |", text)
        self.assertIn("|  | TC-SMK-0001 |", text)
        exported = self.workbook(self.entry)
        self.assertEqual([r["用例ID"] for r in exported], ids)
        self.assertEqual([r["功能点编号"] for r in exported], ["FP-2", "FP-10", "", "", ""])
        self.assertEqual([r["功能点名称"] for r in exported], ["查看", "", "", "", ""])

    def test_invalid_layout(self):
        self.put([draft(1)])
        valid = json.loads(self.first.read_text())
        for field, value in (("functional_point_id", "FP-1"), ("functional_point_id", None),
                             ("functional_point_id", ""), ("functional_point_name", "查看")):
            write(self.first, dict(valid, **{field:value}))
            for source in (self.first, self.entry):
                with self.assertRaises(ValueError):
                    read_input(source)
        self.first.unlink()
        target = self.cases / "FP-001_查看" / self.first.name
        for row in (valid, dict(valid, functional_point_id="FP-002")):
            write(target, row)
            for source in (target, self.entry):
                with self.assertRaisesRegex(ValueError, "目录"):
                    read_input(source)
        write(target, dict(valid, functional_point_id="FP-001"))
        write(self.first, valid)
        with self.assertRaisesRegex(ValueError, "重复"):
            read_input(self.entry)

    def test_update_move_remove_classification_and_delete(self):
        self.put([draft(1,"FP-007"),draft(2)], "--point", "FP-007=操作")
        subdir = self.cases / "FP-007_操作"
        prior = subdir / self.first.name
        original = json.loads(prior.read_text())
        write(prior, dict(original, functional_point_name="操作", extra={"value":7}))
        module_doc = json.loads(self.entry.read_text())
        summary = read_input(self.entry).linked["summary"]
        summary.write_text("[引用](./cases/FP-007_操作/TC-SMK-0001.json)\n" + summary.read_text())
        frozen = shutil.copytree(self.module, self.tmp / "before/示例项目/冒烟")
        cid = original["case_id"]
        plain = dict(draft(1), case_id=cid)
        body = write(self.tmp / "input.json", plain)
        self.assertIn("隐式", run(*self.generate, "--put", body, success=False))
        args = [*self.generate, "--unclassify", cid]
        before = snapshot(self.module)
        preview = json.loads(run(*args, "--dry-run"))
        self.assertEqual(before, snapshot(self.module))
        self.assertEqual(json.loads(run(*args)), preview)
        self.assertFalse(subdir.exists())
        self.assertEqual(json.loads(self.first.read_text()), dict(plain, extra={"value":7}))
        self.assertEqual(json.loads(self.entry.read_text()), module_doc)
        self.assertIn("[引用](./cases/TC-SMK-0001.json)", summary.read_text())
        self.assertIn("功能点 0", summary.read_text())
        diff = json.loads(run(GEN/"check_case_update.py", frozen, self.module, "--allow-id", cid, "--json"))
        self.assertEqual(list(diff["moved"]), [cid])
        self.assertFalse(diff["added"] or diff["deleted"])
        self.assertFalse(json.loads(run(*args))["write"])
        self.put([dict(plain, title="修改标题")])
        self.assertEqual(json.loads(self.first.read_text())["title"], "修改标题")
        run(*self.generate, "--move", cid+"=FP-007", "--point", "FP-007=操作")
        self.assertTrue(prior.exists())
        self.assertIn("[引用](./cases/FP-007_操作/TC-SMK-0001.json)", summary.read_text())
        self.assertFalse(self.first.exists())
        material = subdir / "保留.md"
        material.write_text("附加材料", encoding="utf-8")
        run(*args)
        self.assertTrue(material.exists())
        run(*self.generate, "--delete", "TC-SMK-0002")
        self.assertEqual(self.put([draft(3)])["last_case_no"], 3)

    def test_current_feedback_from_local_and_git(self):
        from serial_example import git
        self.put([draft(1)])
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "准备无分类合成输入")
        sha = git(self.root, "rev-parse", "main")
        row = json.loads(self.first.read_text())
        cid = row["case_id"]
        path = self.entry.relative_to(self.root).as_posix()
        old = "TC-FP001-001"
        comment = dict(id=1, case_id=cid, original_case_id=old, text="保留原始意见",
                       quote=row, target_commit_sha=sha, blocking=1, status="open",
                       anchor_outdated=0, replies=[{"text":"已确认"}])
        feedback = dict(workflow_mode="case-review", project="示例项目", module="冒烟",
                        input_branch="main", cases_path=path, candidate_commit_sha=sha,
                        comments=[comment], case_reviews=[dict(case_id=cid, status="pending", old_case_id=old)])
        file = write(self.module / "review.json", feedback)
        git(self.root, "add", ".")
        feedback_sha = git(self.root, "commit-tree", git(self.root, "write-tree"), "-p", sha,
                           "-m", "保存合成反馈样本")
        git(self.root, "branch", "feedback-sample", feedback_sha)
        tool = GEN / "read_review_feedback.py"
        for args in ((tool, "--feedback-file", file, "--cases", self.entry),
                     (tool, "--repo", self.root, "--cases-path", path, "--input-ref", "main",
                      "--feedback-branch", "feedback-sample")):
            group, = json.loads(run(*args, "--case-id", cid, "--json"))["groups"]
            self.assertEqual(group["case_id"], cid)
            self.assertEqual(group["review"], {"case_id":cid, "status":"pending"})
            self.assertNotIn(old, json.dumps(group))
            self.assertNotIn(old, run(*args))
            self.assertEqual(group["comments"][0]["quote"], row)
            self.assertEqual(json.loads(run(*args, "--case-id", old, "--json"))["groups"], [])
        self.assertEqual(group["comments"][0]["verification"], "引用与版本一致")
        self.assertEqual(json.loads(file.read_text()), feedback)

    def test_offline_renumber_direct_and_mixed_leaves(self):
        from serial_example import git
        from case_id_map import validate_map
        from renumber_cases import convert
        git(self.root, "init", "-q", "-b", "main")
        codes = {"冒烟":"SMK", "混合":"MIX"}
        for name in codes:
            folder = self.module.parent / name
            write(folder / "module.json", {"schema_version":"4.0"})
            for n in (10,2):
                cid = f"TC-OLD-{n}"
                write(folder / "cases" / (cid + ".json"), dict(draft(n), case_id=cid, custom={"n":n}))
            if name == "混合":
                write(folder / "cases/FP-4_分类/TC-OLD-20.json", dict(draft(20, "FP-4"), case_id="TC-OLD-20"))
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "冻结无分类和混合用例")
        out = self.tmp / "bundle"
        before = snapshot(self.module.parent)
        report = convert(self.root, self.module.parent, codes, git(self.root, "rev-parse", "main"), out)
        self.assertEqual(report["total"], 5)
        mapping = json.loads((out / "case-id-map.json").read_text())
        self.assertEqual(str(validate_map(mapping)), "示例项目")
        for group in mapping["modules"]:
            flat = group["module"] == "冒烟"
            self.assertEqual([e["old_id"] for e in group["entries"]],
                             ([] if flat else ["TC-OLD-20"]) + ["TC-OLD-2", "TC-OLD-10"])
            for pair in group["entries"]:
                prior = json.loads((self.root / pair["old_path"]).read_text())
                dest = out / "tree" / pair["new_path"]
                self.assertEqual(json.loads(dest.read_text()), dict(prior, case_id=pair["new_id"]))
                self.assertEqual(dest.parent.name == "cases", "functional_point_id" not in prior)
                self.assertNotIn("old_id", json.loads(dest.read_text()))
        self.assertEqual(snapshot(self.module.parent), before)
        run(GEN/"check_project.py", "--project", out/"tree/示例项目")

    def test_v3_unclassified_requires_explicit_conversion(self):
        from test_contract_and_export import fixture
        doc = fixture()
        original = doc["cases"][0]
        del original["functional_point_id"]
        source = write(self.module / "输入.json", doc)
        script = [GEN / "migrate_cases.py", source, "--root", self.root, "--module-code", "SMK"]
        run(*script, success=False)
        pre = self.tmp / "preview.json"
        output = self.tmp / "out"
        run(*script, "--allow-unclassified", "--report", pre)
        run(*script, "--allow-unclassified", "--precheck", pre, "--output", output)
        leaf = output / self.first.relative_to(self.root)
        row = json.loads(leaf.read_text())
        self.assertEqual(row["case_id"], self.first.stem)
        self.assertFalse({"functional_point_id", "functional_point_name", "old_id", "original_case_id"} & row.keys())
        self.assertEqual(json.loads(source.read_text()), doc)
        for invalid in (dict(functional_point_id=""), dict(functional_point_id=None), dict(functional_point_name="存在")):
            write(source, dict(doc, cases=[dict(original, **invalid)]))
            run(*script, "--allow-unclassified", success=False)

    def test_remove_all_points_from_nineteen_cases(self):
        self.put([draft(i, "FP-001") for i in range(1,20)], "--point", "FP-001=入口")
        data = read_input(self.module)
        args = [value for row in data.cases for value in ("--unclassify", row["case_id"])]
        run(*self.generate, *args)
        after = read_input(self.module)
        expected = [{k:v for k,v in row.items() if k != "functional_point_id"} for row in data.cases]
        self.assertEqual(after.cases, expected)
        self.assertEqual(after.points, {})
        self.assertEqual(after.last_case_no, 19)
        self.assertTrue(all(Path(p).parent == Path("cases") for p in after.paths.values()))
        text = after.linked["summary"].read_text(encoding="utf-8")
        self.assertIn("用例总数 19 · 功能点 0", text)
        self.assertEqual(text.count("功能点"), 1)
        lines = [line for line in text.splitlines() if line.startswith("|")]
        self.assertEqual(len(lines), 21)
        self.assertTrue(all(line.count("|") == 4 for line in lines))
        self.assertEqual([s.split("|")[1].strip() for s in lines[2:]], [r["case_id"] for r in expected])
        exported = self.workbook(self.module)
        self.assertEqual(len(exported), 19)
        self.assertTrue(all(len(r) == 19 and not (r["功能点编号"] or r["功能点名称"]) for r in exported))
        self.assertFalse(json.loads(run(*self.generate, *args))["write"])
