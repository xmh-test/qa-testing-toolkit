import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_contract_and_export import SKILLS, fixture
from case_scope import discover, folder_identity, select
from check_case_links import check_links
from check_case_update import compare
from read_review_feedback import analyze, feedback_path
from test_case_contract import ValidationError, validate
from skill_trial import sample

GEN = SKILLS / "test-case-generator"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


class Maintenance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.doc = fixture()
        self.cid = self.doc["cases"][0]["case_id"]
        self.before = write(self.root/"before.json", self.doc)
        del self.doc["cases"][0]["directory"]
        self.after = write(self.root/"after.json", self.doc)

    def test_discovery_and_links(self):
        rel = "4-test_cases/目录项目/目标模块/"
        doc = self.doc
        for name in ("旧20261020.json", "新2026-10-21_15-30-05.json"):
            path = write(self.root/rel/name, doc)
        write(self.root/rel/"config.json", {"enabled": True})
        write(self.root/rel/"ios.json", {"schema_version":"3.0", "metadata":{"platform":"mobile"}, "cases":[]})
        rows = discover(self.root, "目录项目", "目标模块", "web", legacy_batches=True)
        self.assertEqual(rows["modules"][0]["current"], rel+name)
        self.assertEqual(check_links(path,self.root)[0], {})
        write(self.root/rel/"不明确.json",doc)
        self.assertEqual(discover(self.root,"目录项目","目标模块","web",legacy_batches=True)["modules"][0]["status"],"ambiguous")
        self.assertEqual(folder_identity("abc.json"), ("未分类", "abc"))
        self.assertEqual(folder_identity("test_cases/a/f.json"), ("未分类","a"))
        for paths in (["20261101.json","a20261101.json"],["a/20260101.json","b/20260102.json"],
                      ["20261301.json","20261102.json"], ["20260101_20260202.json","20261003.json"]):
            self.assertIsNone(select(paths))

    def test_platforms_agree_in_discovery_and_validation(self):
        path = self.root / "项目" / "模块" / "cases.json"
        case = self.doc["cases"][0]
        case["directory"] = "旧项目|app|旧模块"
        for value in ("web", "mobile", "desktop", "api", "mobile|desktop"):
            with self.subTest(platform=value):
                self.doc["metadata"]["platform"] = value
                case["tags"] = value.split("|")
                validate(self.doc)
                write(path, self.doc)
                result = discover(self.root, "项目", "模块")
                self.assertEqual(result["errors"], [])
                self.assertEqual([m["platform"] for m in result["modules"]], [value])

        case["tags"] = ["mobile"]
        for value in ("app", "pc", "all", "mobile|pc", "mobile|mobile", "mobile|", None):
            with self.subTest(platform=value):
                self.doc["metadata"]["platform"] = value
                with self.assertRaisesRegex(ValidationError, "metadata[.]platform"):
                    validate(self.doc)
                write(path, self.doc)
                result = discover(self.root, "项目", "模块")
                self.assertEqual(result["modules"], [])
                self.assertEqual(result["errors"][0]["error"], "平台无效")

    def test_scope_and_fields(self):
        result = compare(self.before,self.after,allow_id=["other"])
        self.assertTrue(result["errors"])
        self.assertEqual(result["modified"][self.cid],["directory"])
        self.assertTrue(compare(self.before,self.after,allow_field=["title"])["errors"])
        self.doc["cases"][0]["steps"]="1. 打开"
        with self.assertRaises(ValidationError):
            compare(self.before,write(self.after,self.doc))

    def test_latest_batch_materials_follow_its_own_metadata(self):
        for day in ["20261101", "20261102"]:
            path = self.root/"项目"/"模块"
            self.doc["metadata"].update(source=f"./{day}.md；外部补充说明", artifacts={"summary": f"{day}-总结.md"})
            write(path/f"{day}.json", self.doc)
            (path/f"{day}.md").write_text("依据", encoding="utf-8")
            (path/f"{day}-总结.md").write_text("总结", encoding="utf-8")
        row, = discover(self.root, "项目", legacy_batches=True)["modules"]
        self.assertEqual(row["materials"], {"source":"项目/模块/20261102.md", "summary":"项目/模块/20261102-总结.md"})
        (path/"20261102.md").unlink()
        row, = discover(self.root, "项目", legacy_batches=True)["modules"]
        self.assertEqual(row["status"], "invalid_reference")
        self.assertTrue(row["current"].endswith("20261102.json"))

    def test_renumber_swap_and_reuse(self):
        row = self.doc["cases"][0]
        row["case_id"]="TC-FP001-002"
        self.assertIn("重新编号",str(compare(self.before,write(self.after,self.doc))["errors"]))
        hist = write(self.root/"old.json",self.doc)
        row["expected"]="1. 另一条\n2. 新结果"
        self.assertIn("复用",str(compare(self.before,write(self.after,self.doc),history=[hist])["errors"]))

    def test_one_update_in_large_module(self):
        doc = sample()
        before = write(self.before, doc)
        target = doc["cases"][516]
        target["expected"] += "，显示可见条目总数"
        result = compare(before, write(self.after, doc), allow_id=[target["case_id"]], allow_field=["expected"])
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["modified"], {"TC-FP001-517":["expected"]})
        self.assertEqual(result["unchanged"], 999)
        doc["cases"][517]["priority"] = "P0"
        self.assertIn("TC-FP001-518", str(compare(before, write(self.after,doc),
                                                allow_id=[target["case_id"]])["errors"]))

    def test_trace_and_counts(self):
        path = self.root/"summary.md"
        raw = (GEN/"references/test_case_template_v3.md").read_text()
        summary = (raw.replace("| 用例总数 | |","| 用例总数 | 1 |")
                   .replace("| 最终用例数 | |","| 最终用例数 | 1 |")
                   .replace("| P0 / P1 / P2 / P3 | |","| P0 / P1 / P2 / P3 | 0 / 1 / 0 / 0 |")
                   .replace("| | | | | 已覆盖/待确认/未覆盖/N/A |","| REQ-001 | AC-001 | FP-001 | TC-FP001-001 | 已覆盖 |"))
        path.write_text(summary)
        self.assertFalse(compare(self.before,self.after,summary=path)["errors"])
        path.write_text(summary.replace("AC-001","AC-002"))
        self.assertIn("AC-001",str(compare(self.before,self.after,summary=path)["errors"]))
        path.write_text(summary.replace("AC-001","AC-001, AC-777"))
        self.assertIn("AC-777",str(compare(self.before,self.after,summary=path)["errors"]))
        path.write_text(summary.replace("| 用例总数 | 1 |","| 用例总数 | 2 |"))
        with self.assertRaises(ValidationError):
            compare(self.before,self.after,summary=path)

    def feedback(self, sha="a"*40):
        comment=dict(case_id=self.cid,field="expected",text="请核对",quote=json.dumps(self.doc["cases"][0]["expected"]),
                     created_at="now",target_commit_sha=sha,author="synthetic",replies=[{"author":"other","text":"回复"}])
        return dict(schema_version="1.0",project="项目",module="模块",cases_path="项目/模块/用例.json",
                    workflow_mode="case-review",feedback_version=4,candidate_commit_sha=sha,
                    case_reviews=[dict(case_id=self.cid,status="pending")],
                    comments=[dict(comment,id=1,status="resolved",blocking=0,anchor_outdated=0),
                              dict(comment,id=2,status="open",blocking=0,anchor_outdated=1),
                              dict(comment,id=3,status="open",blocking=1,anchor_outdated=0)])

    def test_threads_after_undo(self):
        fb=self.feedback()
        group=analyze(self.doc,fb,"a"*40)["groups"][0]
        self.assertEqual(group["review"]["status"],"pending")
        self.assertEqual([t["id"] for t in group["comments"]],[3,2])
        self.assertEqual(group["comments"][0]["replies"][0]["text"],"回复")
        self.assertIn("锚点",group["comments"][1]["verification"])
        self.assertEqual(analyze(self.doc,fb,status="resolved")["groups"][0]["comments"][0]["id"],1)
        self.assertFalse(analyze(self.doc,fb,case_ids=["other"])["groups"])
        self.assertTrue(analyze(self.doc,fb,"b"*40)["warnings"])
        self.doc["cases"][0]["expected"]="1. changed"
        self.assertIn("变化",analyze(self.doc,fb,"a"*40)["groups"][0]["comments"][0]["verification"])
        with self.assertRaises(ValidationError):
            analyze(self.doc,fb,cases_path="另一个.json")
        with self.assertRaises(ValidationError):
            feedback_path("../bad.json")

    def test_read_local_and_arbitrary_git_refs(self):
        script=GEN/"scripts/read_review_feedback.py"
        def git(*args):
            return subprocess.check_output(["git","-C",str(self.root),*args]).decode().strip()
        def read(*args):
            return json.loads(subprocess.check_output([sys.executable,str(script),"--json",*args]))
        git("init","-q","-b","topic/one")
        git("config","user.name","Synthetic")
        git("config","user.email","qa@example.invalid")
        cases="项目/模块/用例.json"
        write(self.root/cases,self.doc)
        git("add",cases)
        git("commit","-qm","input")
        sha=git("rev-parse","HEAD")
        fb=self.feedback(sha)
        branch="review/custom-123"
        git("switch","-qc",branch)
        name=feedback_path(cases)
        self.assertEqual(name,"项目/模块/用例.review.json")
        self.assertEqual(feedback_path("x/cases.json"),"x/review.json")
        path=write(self.root/name,fb)
        git("add",name)
        git("commit","-qm","feedback")
        file_result=read("--cases",self.after,"--feedback-file",path,"--blocking","1")
        self.assertEqual(len(file_result["groups"][0]["comments"]),1)
        self.assertTrue(file_result["warnings"])
        git("switch","-q","topic/one")
        git("remote","add","sample",str(self.root))
        state=git("status","--porcelain")
        args=["--repo",self.root,"--input-ref","topic/one","--feedback-branch",branch,"--cases-path",cases]
        for extra in ([],["--remote","sample","--fetch"],["--remote","sample"]):
            data=read(*args,*extra)
            self.assertEqual(data["input_sha"],sha)
            self.assertEqual(data["groups"][0]["comments"][0]["verification"],"引用与版本一致")
        self.assertEqual(git("branch","--show-current"),"topic/one")
        self.assertEqual(git("status","--porcelain"),state)
        self.assertEqual(git("rev-parse","HEAD"),sha)
