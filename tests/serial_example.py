#!/usr/bin/env python3
"""Create a fresh synthetic main snapshot, code suggestions, and detached review data."""
import json
import os
from pathlib import Path
import subprocess
import sys


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def git(root, *args):
    return subprocess.check_output(
        ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "user.name=QA",
         "-c", "user.email=qa@example.invalid", "-c", "commit.gpgsign=false", *args],
        cwd=root, text=True).strip()


def example(dest, prefix=""):
    dest.mkdir()
    repo = dest / "source"
    repo.mkdir()
    project = repo / prefix / "示例项目"
    git(repo, "init", "-q", "-b", "main")
    codes = {"文件管理": "FILE", "收藏管理": "FAV"}
    save(dest / "codes.json", codes)
    shared = "TC-FP001-001"
    for name in codes:
        module = project / name
        save(module / "module.json", {"schema_version": "4.0", "extension": {"note": "保留"},
             "metadata": {"source": "./已有依据.md", "artifacts": {"summary": "./总结.md"}}})
        (module / "已有依据.md").write_text("合成材料。" + shared + "\n", encoding="utf-8")
        (module / "总结.md").write_text(f"# {name}\n\n手写追溯 {shared}。待查 TC-UNKNOWN-7。\n",
                                        encoding="utf-8")
        (module / "图片.bin").write_bytes(b"\x00\xff")
        # Do not infer the FP from the ID. Lexical and numeric ordering deliberately differ.
        cases = [(shared, "FP-10_查看"), ("TC-OLD-10", "FP-2_选择"),
                 ("TC-OLD-2", "FP-2_选择"), ("TC-OLD-1", "FP-10_查看")]
        for i, (cid, group) in enumerate(cases if name == "文件管理" else cases[:1], 1):
            row = dict(case_id=cid, functional_point_id=group.split("_")[0], title=f"{name}样本{i}",
                       platforms=["mobile", "desktop"], priority="P1", case_type="功能用例", destructive=False,
                       precondition=[], steps=[dict(action="打开", expected=f"显示内容{i}", ext={"a": True})],
                       extension={"case_id": shared, "sequence": [2, 1]})
            save(module / "cases" / group / (cid + ".json"), row)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "准备合成用例")
    revision = git(repo, "rev-parse", "main")
    comment = dict(id=1, case_id=shared, status="open", blocking=1, anchor_outdated=0,
                   field="steps[0].expected", quote="显示内容1", text="请核对样本", author="评审人甲",
                   created_at="2025-01-01T00:00:00Z", replies=[{"text":"已记录"}], target_commit_sha=revision)
    feedback = dict(workflow_mode="case-review", project=project.name, module="文件管理", input_branch="main",
                    cases_path=(project / "文件管理/module.json").relative_to(repo).as_posix(),
                    candidate_commit_sha=revision, comments=[comment],
                    case_reviews=[dict(case_id=shared, status="approved"), dict(case_id="TC-OLD-1",status="pending")])
    save(dest / "review.json", feedback)
    (repo / "说明.md").write_text("合成基线\n", encoding="utf-8")
    git(repo, "add", "说明.md")
    git(repo, "commit", "-qm", "在评审修订之后冻结合成输入")
    return project, git(repo, "rev-parse", "main")


if __name__ == "__main__":
    project, sha = example(Path(sys.argv[1]).resolve())
    print(project, sha)
