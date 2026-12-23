"""Synthetic V4 acceptance checks shared by all three skills."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_contract_and_export import SKILLS, EXPORT, REVIEW, fixture
from test_case_contract import read_input, ValidationError

GEN = SKILLS / "test-case-generator/scripts"
CONTRACT = GEN / "test_case_contract.py"


def run(tool, *args, success=True):
    proc = subprocess.run([sys.executable, str(tool), *map(str, args)], text=True, capture_output=True)
    if (proc.returncode == 0) != success:
        raise AssertionError(f"{tool} {args}: {proc.stdout} {proc.stderr}")
    return proc.stdout if success else proc.stderr


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def sample(i=1, fp="FP-001"):
    return dict(case_id=f"TC-{fp.replace('-', '')}-{i:03}", functional_point_id=fp,
                title=f"查看第 {i} 条记录", priority="P1", case_type="功能用例",
                platforms=["desktop", "mobile"], destructive=False, tags=["核心流程"],
                backend_required=True, precondition=["已有测试记录"],
                steps=[dict(action="打开列表", expected="显示记录\n名称可读"),
                       dict(action="查看记录", expected="编号一致")])


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


class V4Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.module = self.root / "项目" / "记录"
        self.entry = self.module / "module.json"
        self.folder = self.module / "cases/FP-001_查看记录"

    def prepare(self):
        write(self.entry, {"schema_version": "4.0", "metadata": {}})
        for i in (2, 1):
            row = sample(i)
            write(self.folder / (row["case_id"] + ".json"), row)

    def test_S01_three_readers(self):
        self.prepare()
        write(self.folder / "config.json", {"theme": "light"})
        before = snapshot(self.root)
        for path in (self.module, self.entry, self.folder / "TC-FP001-002.json"):
            results = [json.loads(run(tool, path, "--json")) for tool in (CONTRACT, REVIEW, EXPORT)]
            self.assertEqual(results[0], results[1])
            self.assertEqual(results[0], results[2])
            self.assertEqual(results[0]["cases"], [sample(2)] if path.parent == self.folder else [sample(), sample(2)])
        self.assertEqual(snapshot(self.root), before)
        source = write(self.root / "old.json", fixture())
        for tool in (CONTRACT, REVIEW, EXPORT):
            self.assertEqual(json.loads(run(tool, source, "--json"))["cases"], fixture()["cases"])

    def generate(self, rows=(), **kwargs):
        from generate_cases import generate
        # Exercise legacy update semantics on an existing unnumbered V4 module.
        if rows and not self.module.exists():
            write(self.entry, {"schema_version": "4.0"})
            first = rows[0]
            write(self.module / "cases" / first["functional_point_id"] / (first["case_id"] + ".json"), first)
        return generate(self.root, "项目", "记录", rows, **kwargs)

    def test_S02_one_module(self):
        row = sample()
        self.generate([row])
        row["title"] = "换一个标题"
        self.generate([row])
        self.generate([row])
        self.assertEqual(list(self.root.rglob("module.json")), [self.entry])
        self.assertEqual(list(self.root.rglob("*.md")), [self.module / "记录_测试用例总结.md"])
        self.assertEqual({p.name for p in self.module.iterdir()}, {"module.json", "记录_测试用例总结.md", "cases"})

    def test_S03_filename(self):
        rows = [dict(sample(i), case_id=f"TC-REC-{i:04}") for i in (1, 2)]
        run(GEN / "generate_cases.py", "--root", self.root, "--project", "项目", "--module", "记录",
            "--module-code", "REC", "--put", write(self.root / "draft.json", rows), "--point", "FP-001=查看记录")
        self.assertEqual(len(list(self.module.rglob("*.json"))), 3)
        for case in rows:
            path = self.folder / (case["case_id"] + ".json")
            self.assertEqual(json.loads(path.read_text()), case)
            self.assertEqual(read_input(path).cases, [case])

    def test_S04_rename(self):
        rows = [sample(), dict(sample(2), title="无权限时禁止查看", case_id="TC-SMOKE-001")]
        self.generate(rows, points={"FP-001": "查看记录"})
        before = snapshot(self.folder)
        self.generate(points={"FP-001": "查看明细"})
        self.assertFalse(self.folder.exists())
        self.assertEqual(snapshot(self.folder.with_name("FP-001_查看明细")), before)
        self.assertEqual(read_input(self.entry).cases, rows)

    def test_S05_reserve_ids(self):
        self.generate([sample(), sample(2)])
        self.generate(delete=["TC-FP001-002"])
        row = sample(3)
        row.pop("case_id")
        self.generate([row])
        self.assertEqual(read_input(self.entry).cases, [sample(), sample(3)])
        with self.assertRaisesRegex(ValidationError, "已删除"):
            self.generate([sample(2)])
        old = fixture()
        old["cases"][0]["case_id"] = "TC-FP001-009"
        self.generate([dict(row, title="历史快照之后的新场景")], history=[write(self.root / "old.json", old)])
        self.assertIn("TC-FP001-010", read_input(self.entry).paths)
        with self.assertRaisesRegex(ValidationError, "1、2"):
            self.generate([row | {"case_id":"A"}, row | {"case_id":"a"}])

    def test_S06_pairs(self):
        self.generate([sample()])
        self.assertEqual(read_input(self.entry).cases[0]["steps"], sample()["steps"])
        before = snapshot(self.root)
        row = sample()
        del row["steps"][0]["expected"]
        with self.assertRaisesRegex(ValidationError, r"steps\[0\].expected"):
            self.generate([row])
        self.assertEqual(before, snapshot(self.root))

    def test_S07_entry_and_platforms(self):
        self.generate([dict(sample(), platforms=["desktop"])])
        first = self.entry.read_bytes()
        self.generate([dict(sample(2), platforms=["mobile"])])
        self.assertEqual(self.entry.read_bytes(), first)
        self.assertEqual(json.loads(first), {"schema_version":"4.0",
                            "metadata":{"artifacts":{"summary":"./记录_测试用例总结.md"}}})
        self.assertEqual(read_input(self.module).report()["platforms"], ["desktop", "mobile"])
        self.generate(delete=[sample(2)["case_id"]])
        self.assertEqual(read_input(self.module).report()["platforms"], ["desktop"])
        self.assertEqual(self.entry.read_bytes(), first)

    def test_S08_local_and_module_errors(self):
        self.prepare()
        path = self.folder / "TC-FP001-001.json"
        second = self.folder.with_name("FP-002") / path.name
        write(second, dict(sample(), functional_point_id="FP-002"))
        self.assertEqual(read_input(path).cases, [sample()])
        err = run(REVIEW, self.module, success=False)
        self.assertIn(str(path), err)
        self.assertIn(str(second), err)
        write(second, dict(sample(), case_id="tc-fp001-001"))
        self.assertIn("大小写", run(REVIEW, self.module, success=False))
        second.unlink()
        write(path, dict(sample(), functional_point_id="FP-002"))
        err = run(REVIEW, self.module, success=False)
        for token in ("FP-001", "FP-002", str(path)):
            self.assertIn(token, err)
        write(path, dict(sample(), steps=[{"action": "查看", "expected": ""}]))
        err = run(REVIEW, path, success=False)
        self.assertIn("steps[0].expected", err)
        self.assertIn(str(path), err)
        write(path, dict(sample(), case_id="TC-OLD"))
        self.assertIn("文件名", run(REVIEW, self.module, success=False))
        write(path, sample())
        write(self.entry, {"schema_version":"4.0", "metadata":{"platform":"web"}})
        self.assertIn("platform", run(REVIEW, self.module, success=False))
        write(self.entry, {"schema_version":"4.0", "metadata":{"source":"../outside.md"}})
        self.assertIn("metadata.source", run(REVIEW, self.module, success=False))

    def test_S08_scope_conflict(self):
        from case_scope import discover
        self.prepare()
        path = write(self.module / "历史.json", fixture())
        write(self.root / "项目/另一个/任意.json", fixture())
        result = discover(self.root)
        self.assertEqual(len(result["modules"]), 2)
        self.assertIn("历史.json", str(result["errors"]))
        self.assertIn("module.json", str(result["errors"]))
        self.assertIn("并存", run(CONTRACT, self.module, success=False))
        path.unlink()
        row, = discover(self.root, module="记录", platform="desktop")["modules"]
        self.assertEqual(row["platforms"], ["desktop", "mobile"])
        self.assertNotIn("platform", row)
        self.entry.write_text("{")
        self.assertIn("module.json", str(discover(self.root)["errors"]))
        self.assertEqual(discover(self.root, module="另一个")["modules"][0]["version"], "3.0")

    def test_S09_incremental(self):
        from check_case_update import compare
        import shutil
        self.generate([sample(i) for i in range(1,11)], points={"FP-001":"查看记录"})
        old = self.root / "before/项目/记录"
        shutil.copytree(self.module, old)
        before = snapshot(self.module)
        changed = sample(3)
        changed["steps"][1]["expected"] = "显示指定的唯一编号"
        self.generate([changed])
        self.assertEqual([k for k,v in snapshot(self.module).items() if before.get(k) != v],
                         ["cases/FP-001_查看记录/TC-FP001-003.json"])
        self.assertEqual(compare(old,self.module,allow_field=["steps"])["errors"], [])
        batch = [changed, sample(11), sample(12)]
        self.generate(batch)
        after = snapshot(self.module)
        self.assertEqual(len([k for k,v in after.items() if before.get(k)!=v]), 4)
        result = compare(old,self.module)
        self.assertEqual(result["modified"],{changed["case_id"]:["steps"]})
        self.assertEqual(result["unchanged"],9)
        self.assertEqual(result["added"],[sample(11)["case_id"],sample(12)["case_id"]])
        self.assertTrue(compare(old,self.module,allow_id=[changed["case_id"]])["errors"])
        self.assertEqual(self.generate(batch)["write"], [])
        self.assertEqual(after,snapshot(self.module))
        self.assertFalse(list(self.root.rglob("*.xlsx")))

    def test_S10_compatible_preview(self):
        source = write(self.module / "原件.json", fixture())
        before = source.read_bytes()
        run(EXPORT, source)
        self.assertEqual(source.read_bytes(), before)
        doc = fixture()
        row = doc["cases"][0]
        row.update(case_id="TC-SMOKE-001", title="冒烟", tags=["desktop","核心","mobile","desktop"],
                   steps=["打开", "查看"], expected=["显示列表", "记录一致\n状态不变"], vendor={"x":7})
        write(source, doc)
        original = source.read_bytes()
        result = json.loads(run(REVIEW,source,"--compat"))
        self.assertEqual(result["raw"], doc)
        self.assertEqual(result["cases"][0]["steps"][1]["expected"], "记录一致\n状态不变")
        self.assertEqual(result["cases"][0]["platforms"],["desktop","mobile"])
        self.assertTrue(result["warnings"])
        self.assertEqual(result["extensions"][0]["value"], {"x":7})
        run(EXPORT, source, "--compat")
        self.assertEqual(source.read_bytes(), original)
        self.assertFalse(self.entry.exists())
        with self.assertRaisesRegex(ValidationError, "V3"):
            self.generate([sample()])

    def test_S11_dimensions(self):
        rows = [sample(), dict(sample(2),destructive=True,backend_required=False),
                dict(sample(3),platforms=["api"])]
        del rows[1]["tags"]
        del rows[2]["backend_required"]
        self.generate(rows)
        cases = read_input(self.entry).cases
        self.assertEqual([c.get("backend_required") for c in cases],[True,False,None])
        self.assertNotIn("tags",cases[1])
        self.assertNotIn("backend_required",cases[2])
        for field,value in (("backend_required",0),("backend_required",None),("destructive","否"),
                            ("platforms",[]),("tags",["web"]),("tags",["destructive"])):
            with self.subTest(field=field), self.assertRaisesRegex(ValidationError,field):
                self.generate([dict(sample(),**{field:value})])

    def test_S12_summary(self):
        a = dict(sample(),requirement_ids=["R1"], acceptance_criteria_ids=["AC1"])
        b = dict(sample(2, "FP-002"),priority="P0",requirement_ids=["R1","R2"])
        self.generate([a,b])
        summary = read_input(self.entry).linked["summary"]
        text = summary.read_text()
        self.assertIn("用例总数 2 · 功能点 2 · 需求 2 · 验收标准 1", text)
        self.assertIn("P0 1 · P1 1", text)
        summary.write_text("人工记录\n"+text)
        self.generate(delete=[b["case_id"]])
        self.assertIn("用例总数 1 · 功能点 1 · 需求 1 · 验收标准 1",summary.read_text())
        self.assertIn("人工记录",summary.read_text())
        run(REVIEW,self.module,"--summary",summary)
        summary.write_text(summary.read_text().replace("P0 0","P0 1"))
        self.assertIn("统计",run(REVIEW,self.entry,"--summary",summary,success=False))

    def test_S13_source(self):
        from check_case_links import check_links
        self.generate([sample()])
        self.assertNotIn("source",read_input(self.entry).metadata)
        self.assertEqual(len(list(self.root.rglob("*.md"))),1)
        source = self.module / "已有需求.md"
        source.write_text("约定")
        self.generate(source="./已有需求.md")
        self.assertEqual(check_links(self.module,self.root)[0]["source"], source)
        self.generate(source="已有需求.md")
        (self.root / "已有需求.md").write_text("另一份")
        err = run(REVIEW,self.entry,"--root",self.root,success=False)
        self.assertIn("metadata.source",err)
        self.assertIn(str(source),err)
        self.assertIn("歧义",err)
        self.assertEqual(json.loads(self.entry.read_text())["metadata"]["source"],"已有需求.md")
        self.assertNotIn("requirement_ids", read_input(self.entry).cases[0])
        (self.module / "记录_测试用例总结.md").unlink()
        result = read_input(self.module)
        self.assertNotIn("summary",result.linked)
        self.assertTrue(result.warnings)

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "core.quotePath=false", "-c", "user.name=QA",
             "-c", "user.email=qa@example.invalid", "-c", "commit.gpgsign=false",
             *args], cwd=self.root, text=True).strip()

    def test_S14_git_scope(self):
        self.git("init", "-q", "-b", "test-input")
        self.generate([sample(), sample(2), sample(3, "FP-002")], points={"FP-001": "查看记录"})
        note = self.root / "说明.md"
        note.write_text("旧")
        self.git("add", ".")
        self.git("commit", "-qm", "初始样本")
        sha = self.git("rev-parse", "HEAD")
        note.write_text("其他变动")
        rows = [dict(sample(3, "FP-002"), title="目标变动"), sample(4, "FP-002")]
        args = dict(delete=[sample(2)["case_id"]], points={"FP-001": "浏览记录"})
        before = snapshot(self.module)
        plan = self.generate(rows, dry_run=True, **args)
        self.assertEqual(snapshot(self.module), before)
        self.assertEqual(plan, self.generate(rows, **args))
        self.assertEqual(self.git("rev-parse", "HEAD"), sha)
        self.assertEqual(self.git("diff", "--cached"), "")
        self.git("add", "-A", "--", "项目/记录")
        diff = self.git("diff", "--cached", "--name-status", "--find-renames=100%")
        self.assertEqual(sorted(line.split("\t")[0] for line in diff.splitlines()), ["A", "D", "M", "M", "R100"])
        self.assertIn("FP-001_浏览记录", diff)
        self.assertEqual(self.git("diff", "--name-only"), "说明.md")

    def test_S15_platform_expanded_quotes_preserve_meaning(self):
        from read_review_feedback import compare_anchor
        row = sample()
        row.pop("tags")
        row["platforms"].reverse()
        quote = dict(row, tags=[], cleanup=[], requirement_ids=[], acceptance_criteria_ids=[],
                     platforms=sorted(row["platforms"]), functional_point_name="查看记录",
                     source_path="项目/记录/cases/FP-001/TC-FP001-001.json")
        thread = {"quote": json.dumps(quote)}
        self.assertIsNone(compare_anchor(thread, row))
        self.assertIsNone(compare_anchor({"field": "platforms", "quote": quote["platforms"]}, row))
        self.assertIsNone(compare_anchor({"field": "cleanup", "quote": "[]"}, row))
        for change in [dict(backend_required=False), dict(cleanup=["恢复"]), dict(platforms=["desktop"]),
                       dict(tags=["冒烟"]), dict(destructive=True), dict(title="其他标题")]:
            self.assertEqual(compare_anchor(thread, dict(row, **change)), "引用内容已变化")
        self.assertEqual(compare_anchor(dict(thread, anchor_outdated=True), row), "原锚点已变化")

    def test_S15_v4_feedback_isolation(self):
        from generate_cases import generate
        from read_review_feedback import feedback_path
        tool = GEN / "read_review_feedback.py"
        self.git("init", "-q", "-b", "input/a")
        self.generate([sample()])
        other = self.root / "项目" / "其他"
        write(other / "module.json", {"schema_version":"4.0"})
        write(other / "cases/FP-001/TC-FP001-001.json", sample())
        generate(self.root, "项目", "其他", [sample()])
        self.git("add", ".")
        self.git("commit", "-qm", "用例")
        sha = self.git("rev-parse", "HEAD")
        self.git("branch", "input/b")
        self.git("switch", "-qc", "notes/a")
        path = "项目/记录/module.json"
        self.assertEqual(feedback_path(path), "项目/记录/review.json")
        self.assertEqual(feedback_path(path, v4=False), "项目/记录/module.review.json")
        comment = dict(case_id=sample()["case_id"], status="open", blocking=1,
                       field="steps[0].expected", text="待确认", target_commit_sha=sha,
                       anchor_outdated=0, quote=sample()["steps"][0]["expected"])
        fb = dict(workflow_mode="case-review", input_branch="input/a", cases_path=path,
                  project="项目", module="记录", candidate_commit_sha=sha,
                  comments=[dict(comment, id=1), dict(comment, id=2, field="steps[1].expected"),
                            dict(comment, id=3, field="steps[2]"), dict(comment, id=4, target_commit_sha="0"*40),
                            dict(comment, id=5, field="steps", quote=sample()["steps"])])
        local = write(self.root / feedback_path(path), fb)
        write(self.root / "项目/其他/review.json", fb)
        self.git("add", ".")
        self.git("commit", "-qm", "模块反馈")
        output = json.loads(run(tool, "--feedback-file", local, "--cases", self.entry, "--json"))
        self.assertTrue(output["warnings"])
        self.assertIn("模块不一致", run(tool, "--feedback-file", local, "--cases", self.root / "项目/其他",
                                     success=False))
        self.git("switch", "-q", "input/a")
        # Uncommitted content must not leak into an immutable Git review.
        self.generate([dict(sample(), steps=[dict(action="修改", expected="本地")])])
        before = self.git("status", "--short")
        args = ["--repo", self.root, "--feedback-branch", "notes/a", "--json"]
        result = json.loads(run(tool, *args, "--input-ref", "HEAD", "--cases-path", path))
        messages = [t["verification"] for t in result["groups"][0]["comments"]]
        self.assertEqual(messages, ["引用与版本一致", "引用内容已变化", "目标步骤不存在",
                                    "目标版本待核对", "引用与版本一致"])
        self.assertIn("其他输入分支", run(tool, *args, "--input-ref", "input/b", "--cases-path", path,
                                        success=False))
        self.assertIn("路径不一致", run(tool, *args, "--input-ref", "input/a", "--cases-path",
                                     "项目/其他/module.json", success=False))
        self.assertEqual(self.git("status", "--short"), before)
        self.assertEqual(self.git("branch", "--show-current"), "input/a")

    def test_S16_cleanup_and_legacy_action(self):
        from legacy_v3 import preview
        self.generate([sample(), dict(sample(2), cleanup=["清空临时列表", "退出测试账号"])])
        view = run(REVIEW, self.module, "--details")
        self.assertEqual(view.count("清理操作"), 1)
        self.assertIn("2. 退出测试账号", view)
        self.assertLess(view.index("2. 查看记录"), view.index("清理操作"))
        self.assertNotIn("清理操作", run(REVIEW, self.module / "cases/FP-001/TC-FP001-001.json", "--details"))
        source = fixture()
        case = source["cases"][0]
        case.update(steps="1. 清空临时列表", expected="1. 列表为空")
        p = write(self.root / "v3.json", source)
        item = preview(p)["cases"][0]
        self.assertNotIn("cleanup", item)
        self.assertEqual(item["steps"], [{"action":"清空临时列表", "expected":"列表为空"}])
        case["cleanup"] = ["退出测试账号"]
        self.assertEqual(preview(write(p, source))["cases"][0]["cleanup"], ["退出测试账号"])
        with self.assertRaisesRegex(ValidationError, "cleanup"):
            self.generate([dict(sample(), cleanup="清理")])

    @staticmethod
    def workbook(path):
        from zipfile import ZipFile
        from xml.etree import ElementTree as ET
        with ZipFile(path) as archive:
            xml = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            rows = [[c.findtext("./{*}is/{*}t", default="") for c in row.findall("{*}c")]
                    for row in xml.findall(".//{*}row")]
            return [dict(zip(rows[0], values)) for values in rows[1:]]

    def test_S18_independent_xlsx(self):
        root = Path(__file__).parent / "fixtures/manual-v4"
        module = Path("示例项目/记录")
        current = root / "v4" / module
        old = root / "v3" / module / "旧版.json"
        before = snapshot(root)
        xlsx = self.root / "实际.xlsx"
        run(EXPORT, current, "-o", xlsx)
        rows = self.workbook(xlsx)
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(rows[0]), 19)
        a, c, b = rows
        self.assertEqual([r["用例ID"] for r in rows], ["TC-FP001-001", "TC-SMOKE-001", "TC-FP002-001"])
        self.assertEqual([r["后端测试"] for r in rows], ["是", "未设置", "否"])
        self.assertEqual([r["业务标签"] for r in rows], ["核心流程", "冒烟", ""])
        self.assertEqual([r["破坏性"] for r in rows], ["否", "否", "是"])
        self.assertEqual([r["适用端"] for r in rows], ["desktop|mobile", "web", "desktop"])
        self.assertEqual(a["操作步骤"], "1. 打开记录列表\n2. 选择目标记录")
        self.assertEqual(a["预期结果"], "1. 列表显示名称\n编号可见\n2. 详情中的编号与列表一致")
        self.assertEqual([a[k] for k in ("项目","模块","功能点编号","功能点名称","需求编号","验收标准编号")],
                         ["示例项目","记录","FP-001","查看记录","REQ-001","AC-001"])
        self.assertEqual(c["清理操作"], "")
        self.assertEqual(b["清理操作"], "1. 恢复隔离样本")
        run(EXPORT, current / "cases/FP-001_查看记录/TC-SMOKE-001.json", "-o", xlsx)
        self.assertEqual(rows, self.workbook(xlsx))
        run(EXPORT, old, "--compat", "-o", xlsx)
        for row, original in zip(rows, self.workbook(xlsx)):
            self.assertEqual({**row, "功能点名称":""}, original)
        saved = xlsx.read_bytes()
        run(EXPORT, root / "invalid" / module / "需核对.json", "--compat", "-o", xlsx, success=False)
        self.assertEqual(saved, xlsx.read_bytes())
        self.assertEqual(before, snapshot(root))

    def test_S18_export_after_incremental_changes(self):
        self.generate([sample(n) for n in range(1,11)])
        modified = sample(3)
        modified["steps"][0]["expected"] = "新预期"
        self.generate([modified, sample(11), sample(12)])
        self.assertFalse(list(self.root.rglob("*.xlsx")))
        out = self.root / "新增后.xlsx"
        for src in (self.entry, self.module):
            run(EXPORT, src, "-o", out)
            rows = self.workbook(out)
            self.assertEqual(len(rows), 12)
            self.assertEqual([r["用例ID"] for r in rows],[sample(i)["case_id"] for i in range(1,13)])
            self.assertEqual(rows[2]["预期结果"], "1. 新预期\n2. 编号一致")
            self.assertTrue(all(r["操作步骤"].startswith("1. 打开列表\n2. 查看记录") for r in rows))

    def test_replayed_draft_and_number_floor(self):
        draft = sample(7)
        del draft["case_id"]
        self.generate([sample(5)])
        self.generate([draft])
        before = snapshot(self.root)
        self.assertEqual(self.generate([draft])["write"], [])
        self.assertEqual(snapshot(self.root), before)
        self.assertIn("TC-FP001-006", read_input(self.entry).paths)
        with self.assertRaisesRegex(ValidationError, "高于"):
            self.generate([sample(4)])
        self.assertEqual(snapshot(self.root), before)

    def test_buried_old_entry_and_noncase_materials(self):
        self.prepare()
        write(self.folder / "mapping.json", {"case_id":sample()["case_id"], "assertions":[]})
        write(self.folder / "review.json", {"workflow_mode":"case-review", "comments":[]})
        self.assertEqual(read_input(self.module).cases,[sample(),sample(2)])
        old = write(self.module / "archive/旧版.json", fixture())
        self.assertIn(str(old), run(CONTRACT, self.module, success=False))
        with self.assertRaisesRegex(ValidationError, "V3"):
            self.generate([sample(3)])
        old.unlink()
        write(self.folder / "TC-FP001-001.json", {})
        self.assertIn("case_id",run(CONTRACT,self.folder / "TC-FP001-001.json",success=False))

    def test_publish_rollback_on_write_failure(self):
        from unittest.mock import patch
        import generate_cases
        self.generate([sample(), sample(2)], points={"FP-001":"查看记录"})
        before = {p:b for p,(b,_) in snapshot(self.root).items()}
        original = generate_cases.atomic
        def fail(path, data):
            if path.name == "TC-FP001-003.json":
                raise OSError("模拟磁盘写入失败")
            original(path, data)
        with patch.object(generate_cases, "atomic", fail):
            with self.assertRaisesRegex(OSError,"写入失败"):
                self.generate([dict(sample(), title="变更"), sample(3)], points={"FP-001":"改名"})
        self.assertEqual({p:b for p,(b,_) in snapshot(self.root).items()}, before)
        self.assertEqual(read_input(self.module).cases, [sample(),sample(2)])

    def test_no_summary_alias_or_outside_links(self):
        with self.assertRaisesRegex(ValidationError, "总结"):
            self.generate([sample()], source="./记录_测试用例总结.md")
        self.prepare()
        outside = self.root / "不可读.md"
        outside.write_text("外部材料")
        link = self.module / "引用.md"
        try:
            link.symlink_to(outside)
        except OSError:
            self.skipTest("当前平台不允许创建符号链接")
        write(self.entry, {"schema_version":"4.0","metadata":{"source":"./引用.md"}})
        self.assertIn("符号链接", run(CONTRACT,self.entry,success=False))

    def test_numeric_order_and_batched_git(self):
        from read_review_feedback import Repository, git_module
        self.git("init", "-q", "-b", "bulk")
        rows = [sample(1, "FP-1000"), sample(1000), sample(999), sample(1, "FP-999")]
        self.generate(rows)
        self.git("add", ".")
        self.git("commit", "-qm", "跨位数编号")
        repo = Repository(self.root)
        sha = repo.resolve("HEAD")
        expected = [rows[2], rows[1], rows[3], rows[0]]
        self.assertEqual(read_input(self.entry).cases, expected)
        path = "项目/记录/module.json"
        self.assertEqual(git_module(repo, sha, path, repo.read(sha, path))["cases"], expected)
        out = self.root / "跨位数.xlsx"
        run(EXPORT, self.entry, "-o", out)
        self.assertEqual([r["用例ID"] for r in self.workbook(out)], [r["case_id"] for r in expected])

    def test_large_module_one_change_and_workbook(self):
        from read_review_feedback import Repository, git_module
        self.git("init", "-q", "-b", "test-input")
        rows = [sample(i) for i in range(1, 1001)]
        self.generate(rows, points={"FP-001": "查看记录"})
        self.git("add", ".")
        self.git("commit", "-qm", "千条合成用例")
        repo = Repository(self.root)
        sha = repo.resolve("HEAD")
        entry = "项目/记录/module.json"
        self.assertEqual(git_module(repo, sha, entry, repo.read(sha, entry))["cases"], rows)
        rows[516]["steps"][0]["expected"] = "仅变更第 517 条预期"
        plan = self.generate([rows[516]])
        self.assertEqual(plan["write"], [str(self.folder / "TC-FP001-517.json")])
        self.assertFalse(self.generate(rows)["write"])
        out = self.root / "汇总.xlsx"
        run(EXPORT, self.entry, "-o", out)
        exported = self.workbook(out)
        self.assertEqual(len(exported), len(rows))
        for row, sheet in zip(rows, exported):
            self.assertEqual(row["case_id"], sheet["用例ID"])
            for field, label in (("action", "操作步骤"), ("expected", "预期结果")):
                lines = [f"{i}. {s[field]}" for i, s in enumerate(row["steps"], 1)]
                self.assertEqual(sheet[label], "\n".join(lines))
