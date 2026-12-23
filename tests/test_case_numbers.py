"""Synthetic module-number and handoff contract tests."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from serial_example import example, git, save
from test_manual_v4 import GEN, CONTRACT, EXPORT, REVIEW, read_input, run, sample, snapshot, write
from case_id_map import validate_map, verify_group
from case_v4 import json_file
from generate_cases import generate
from renumber_cases import convert
from v4_summary import replace_ids


class RenumberTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.base = self.folder / "example"
        self.project, self.sha = example(self.base, "4-test_cases")
        self.root = self.base / "source"
        self.codes = json_file(self.base / "codes.json")
        self.out = self.folder / "converted"
        self.module = self.project / "文件管理"
        self.new_project = self.out / "tree/4-test_cases/示例项目"
        self.args = (self.root, self.project, self.codes, self.sha)

    def test_S11_qualified_references_and_evidence(self):
        shared = "TC-FP001-001"
        old = "TC-FP001-010"
        mapping = {"模块甲": {shared: "TC-AAA-0001"}, "模块乙": {shared: "TC-BBB-0004"}}
        url = f"https://example.invalid/blob/{'a'*40}/目录/{shared}.json"
        evidence = f"[来源·模块甲/{shared}]({url})"
        text = (f"模块甲/{shared}、模块乙/{shared}，`{shared}`。\n"
                f"其他/{shared}、未知 {old}，{shared}-100\n"
                f"{evidence}\n"
                "| 历史旧号 | 旧用例 ID | 现编号 |\n| --- | --- | --- |\n"
                f"| {shared} | {shared} | 模块乙/{shared} |\n"
                f"旧编号：{shared}\n")
        unresolved, kept = [], []
        got = replace_ids(text, mapping, "模块甲", unresolved, kept)
        self.assertIn("模块甲/TC-AAA-0001、模块乙/TC-BBB-0004，`TC-AAA-0001`。", got)
        self.assertIn(f"| {shared} | {shared} | 模块乙/TC-BBB-0004 |", got)
        self.assertIn(evidence, got)
        self.assertIn(f"旧编号：{shared}", got)
        self.assertEqual([i["reference"] for i in unresolved], [shared, old, shared+"-100"])
        self.assertTrue(kept)

    def test_S11_relative_links_and_cell_boundaries(self):
        shared = "TC-FP001-001"
        fp = "FP-10_选择、显示与保存"
        (self.module / "cases/FP-10_查看").rename(self.module / "cases" / fp)
        link = f"[{shared}](./cases/{fp}/{shared}.json)"
        cross = f"[{shared}](../收藏管理/cases/FP-10_查看/{shared}.json)"
        fixed = f"[来源·{shared}](https://example.invalid/blob/{self.sha}/{shared}.json)"
        missing = f"[{shared}](./cases/错误/{shared}.json)"
        summary = (f"| 早期编号 | 依据 | 验收标准 | 当前用例 |\n| --- | --- | --- | --- |\n"
                   f"| {shared} | {fixed} | 快照与来源 | {shared} |\n\n"
                   f"「文件管理/{shared}、收藏管理/{shared}」\n{link} {cross} {missing}\n")
        (self.module / "总结.md").write_text(summary, encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "补充相对路径与历史依据")
        report = convert(self.root, self.project, self.codes, git(self.root, "rev-parse", "main"), self.out)
        target = self.new_project / "文件管理"
        got = (target / "总结.md").read_text(encoding="utf-8")
        self.assertIn(f"| {shared} | {fixed} | 快照与来源 | TC-FILE-0003 |", got)
        self.assertIn("「文件管理/TC-FILE-0003、收藏管理/TC-FAV-0001」", got)
        for original, new in ((link,"TC-FILE-0003"), (cross,"TC-FAV-0001")):
            changed = original.replace(shared, new)
            self.assertIn(changed, got)
            self.assertTrue((target / changed.split("](")[1][:-1]).is_file())
        self.assertIn(missing, got)
        self.assertEqual({e["qualifier"] for e in report["unresolved"] if e["module"] == "文件管理"}, {f"./cases/错误/{shared}.json"})

    def test_S15_real_fields_and_repeat(self):
        shared = "TC-FP001-001"
        summary = self.module / "总结.md"
        summary.write_text(f"文件管理/{shared}、收藏管理/{shared}。\n原编号：{shared}\n", encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "增加合成跨模块引用")
        sha = git(self.root, "rev-parse", "refs/heads/main")
        before = snapshot(self.project)
        cmd = [GEN / "renumber_cases.py", "--root", self.root, "--project", self.project,
               "--codes", self.base / "codes.json", "--input-branch", "main", "--source-commit", sha]
        preview = json.loads(run(*cmd))
        self.assertFalse(self.out.exists())
        dests = (self.out, self.folder / "repeat")
        for dest in dests:
            result = json.loads(run(*cmd, "--output", dest))
            self.assertEqual(result, preview)
            self.assertEqual(result, json_file(dest / "report.json"))
            self.assertEqual(result["total"], 5)
            self.assertFalse((dest / "tree/case-id-map.json").exists())
        def contents(path):
            return {n:b for n,(b,_) in snapshot(path).items()}
        self.assertEqual(contents(dests[0]), contents(dests[1]))
        self.assertEqual(before, snapshot(self.project))
        self.assertEqual(git(self.root, "status", "--short"), "")
        mapping = json_file(self.out / "case-id-map.json")
        self.assertEqual(str(validate_map(mapping)), "4-test_cases/示例项目")
        self.assertEqual((mapping["source_commit"], mapping["input_branch"]), (sha, "main"))
        self.assertEqual((self.new_project / "文件管理/总结.md").read_text(),
                         f"文件管理/TC-FILE-0003、收藏管理/TC-FAV-0001。\n原编号：{shared}\n")
        for group in mapping["modules"]:
            name = group["module"]
            source = self.project / name
            target = self.new_project / name
            old = json_file(source / "module.json")
            self.assertEqual(json_file(target / "module.json"), dict(old, module_code=self.codes[name],
                                                                    last_case_no=len(group["entries"])))
            for material in ("已有依据.md", "图片.bin"):
                self.assertEqual((source / material).read_bytes(), (target / material).read_bytes())
            for e in group["entries"]:
                old = json_file(self.root / e["old_path"])
                new = json_file(self.out / "tree" / e["new_path"])
                self.assertEqual(old.pop("case_id"), e["old_id"])
                self.assertEqual(new.pop("case_id"), e["new_id"])
                self.assertEqual(old, new)
                raw = json.dumps(old, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
                self.assertEqual(hashlib.sha256(raw.encode()).hexdigest(), e["content_sha256"])
        files = next(g for g in mapping["modules"] if g["module"] == "文件管理")
        self.assertEqual([e["old_id"] for e in files["entries"]], ["TC-OLD-2","TC-OLD-10",shared,"TC-OLD-1"])

    def test_S15_fail_closed(self):
        convert(*self.args, self.out)
        with self.assertRaisesRegex(ValueError, "覆盖"):
            convert(*self.args, self.out)
        with self.assertRaisesRegex(ValueError, "源根目录"):
            convert(*self.args, self.root / "other")
        with self.assertRaisesRegex(ValueError, "编码"):
            convert(self.root, self.project, {k:"AAA" for k in self.codes}, self.sha)
        with self.assertRaisesRegex(ValueError, "main"):
            convert(self.root, self.project, self.codes, "0"*40)
        mapping = json_file(self.out / "case-id-map.json")
        for field, value in (("old_path","../x.json"), ("new_path","/tmp/b.json"), ("new_id","TC-AAA-0002"),
                             ("old_id","OTHER"), ("content_sha256","f"*63)):
            doc = copy.deepcopy(mapping)
            doc["modules"][0]["entries"][0][field] = value
            with self.assertRaises(ValueError):
                validate_map(doc)
        for field, value in (("schema_version","other"),("input_branch","other"),("source_commit","bad")):
            with self.assertRaises(ValueError):
                validate_map(dict(mapping, **{field:value}))
        group = next(g for g in mapping["modules"] if g["module"] == "文件管理")
        src, dst = read_input(self.module), read_input(self.new_project / "文件管理")
        base = self.module.relative_to(self.root)
        with self.assertRaises(ValueError):
            verify_group(base, dict(group, entries=group["entries"][1:]), src, dst)
        dst.cases[0]["extension"]["sequence"].reverse()
        with self.assertRaisesRegex(ValueError, "内容变化"):
            verify_group(base, group, src, dst)
        (self.module / "已有依据.md").write_text("不同材料")
        with self.assertRaisesRegex(ValueError, "不一致"):
            convert(*self.args)

    def test_S14_explicit_git_proof_and_feedback_isolation(self):
        convert(*self.args, self.out)
        shutil.rmtree(self.project)
        shutil.copytree(self.new_project, self.project)
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "验证隔离换号反馈")
        main = git(self.root, "rev-parse", "main")
        review = json_file(self.base / "review.json")
        original = review["comments"][0]
        entry = review["cases_path"]
        mapping = self.out / "case-id-map.json"
        cmd = [GEN / "read_review_feedback.py", "--repo", self.root, "--input-ref", "main",
               "--cases-path", entry, "--id-map", mapping, "--json"]
        local = cmd + ["--feedback-file", self.base / "review.json"]
        before = snapshot(self.project)
        result = json.loads(run(*local, "--case-id", "TC-FILE-0003"))
        group, = result["groups"]
        self.assertEqual(group["case_id"], "TC-FILE-0003")
        self.assertEqual(group["review"]["status"], "approved")
        thread, = group["comments"]
        self.assertEqual(thread["case_id"], "TC-FILE-0003")
        self.assertNotIn(original["case_id"], json.dumps(result))
        for obj in (thread, group["review"]):
            self.assertFalse({"original_case_id", "original_path", "new_path", "old_id"} & obj.keys())
        self.assertEqual(json.loads(run(*local, "--case-id", original["case_id"]))["groups"], [])
        self.assertIn("换号版本一致", thread["verification"])
        for k in set(original) - {"case_id"}:
            self.assertEqual(thread[k], original[k])
        self.assertEqual(result["warnings"], [])
        self.assertEqual(snapshot(self.project), before)
        self.assertEqual(json.loads(run(*local, "--case-id", "TC-FAV-0001"))["groups"], [])
        self.assertNotEqual(review["candidate_commit_sha"], self.sha)
        self.assertEqual(json_file(self.base / "review.json"), review)
        # A fresh export carries the new number but the old target and the original quote.
        updated = copy.deepcopy(review)
        updated.update(candidate_commit_sha=main, case_reviews=[dict(case_id="TC-FILE-0003", status="pending")])
        updated["comments"][0].update(case_id="TC-FILE-0003", field="case_id", quote=original["case_id"])
        feedback = self.project / "文件管理/review.json"
        save(feedback, updated)
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "封存合成反馈")
        git(self.root, "branch", "feedback-example")
        rows = json.loads(run(*cmd, "--feedback-branch", "feedback-example"))["groups"]
        self.assertEqual(rows[0]["review"]["status"], "pending")
        self.assertIn("换号版本一致", rows[0]["comments"][0]["verification"])
        for wrong in (dict(module="收藏管理"), dict(input_branch="other"), dict(input_branch=None),
                      dict(cases_path=entry.replace("文件管理","收藏管理")), dict(project="其他"),
                      dict(candidate_commit_sha="0"*40), dict(candidate_commit_sha=main),
                      dict(comments=[dict(original, case_id="TC-UNKNOWN-9")]),
                      dict(comments=[dict(original, target_commit_sha="")])):
            path = write(self.base / "wrong.json", dict(review, **wrong))
            run(*cmd, "--feedback-file", path, success=False)
        run(*local, "--input-ref", "HEAD", success=False)
        run(*local, "--cases-path", entry.replace("文件管理","收藏管理"), success=False)
        run(*local, "--fetch", success=False)
        run(*local, "--cases", self.module, success=False)
        forged = json_file(mapping)
        target = next(g for g in forged["modules"] if g["module"] == "文件管理")
        target["entries"][0]["content_sha256"] = "a"*64
        run(*local, "--id-map", write(self.base / "forged.json", forged), success=False)
        json_path = next(self.module.rglob("TC-FILE-0003.json"))
        row = json_file(json_path)
        row["extension"]["sequence"].reverse()
        save(json_path, row)
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "模拟扩展变化")
        self.assertIn("内容变化", run(*local, success=False))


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

    def test_S01_S02_module_grammar_and_legacy(self):
        old = sample()
        save(self.entry, dict(schema_version="4.0"))
        p = self.folder / "cases/FP-001/TC-FP001-001.json"
        save(p, old)
        self.apply([draft(2)])
        self.assertIsNone(read_input(p).module_code)
        self.assertNotIn("module_code", json_file(self.entry))
        with self.assertRaisesRegex(ValueError, "显式迁移"):
            self.apply(module_code="REC")
        for bad in (dict(module_code="REC"), dict(last_case_no=2), dict(metadata={"module_code":"REC"}),
                    *(dict(module_code="REC", last_case_no=n) for n in (True,-1,1.0,"1",None)),
                    *(dict(module_code=c, last_case_no=1) for c in ("AA","AB1","abc","ABCDEFGHI"," 模块","A_B",None))):
            save(self.entry, dict(schema_version="4.0", **bad))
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
        save(self.entry, dict(json_file(self.entry), last_case_no=9999))
        previous = shutil.copytree(self.project, self.tmp / "old" / "示例")
        save(self.entry, dict(json_file(self.entry), last_case_no=4))
        from check_case_update import compare
        self.assertIn("回退", str(compare(previous / "记录", self.folder)["errors"]))
        self.assertEqual(self.apply([draft(5)], history=[previous / "记录"])["last_case_no"], 10000)
        self.assertTrue((self.folder / "cases/FP-001/TC-REC-10000.json").is_file())
        self.assertFalse(compare(previous / "记录", self.folder)["errors"])
        self.apply(delete=["TC-REC-10000"])
        save(self.entry, dict(json_file(self.entry), last_case_no=4))
        with self.assertRaisesRegex(ValueError, "已删除"):
            read_input(self.folder)

    def test_S05_S07_explicit_moves_and_extensions(self):
        self.apply([draft(1), draft(2)], module_code="REC")
        path = self.folder / "cases/FP-001/TC-REC-0001.json"
        doc = dict(json_file(self.entry), external={"count":2})
        save(self.entry, doc)
        row = dict(json_file(path), extra={"data":[1,2]})
        row["steps"][1]["assertion"] = {"label":"原值"}
        save(path, row)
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
        save(path, dict(good, functional_point_id="FP-8"))
        with self.assertRaisesRegex(ValueError, "目录"):
            read_input(path)
        save(path, dict(good, case_id="TC-REC-0002"))
        with self.assertRaisesRegex(ValueError, "文件名"):
            read_input(path)
        save(path, good)
        save(self.folder / "cases/FP-8/TC-REC-0001.json", dict(good, functional_point_id="FP-8"))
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
        save(self.entry, dict(json_file(self.entry), last_case_no=9998))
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
        self.assertIn("acm-case-" + old, guide)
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
        from case_scope import discover
        result = discover(self.root, project="示例", module="记录")
        self.assertFalse(result["errors"])
        self.assertEqual(result["modules"][0]["module_code"], "REC")
        self.assertEqual(result["modules"][0]["last_case_no"], 121)
