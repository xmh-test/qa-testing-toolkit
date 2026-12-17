#!/usr/bin/env python3
"""Read exported case-review threads from files or immutable Git objects on request."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

sys.dont_write_bytecode = True
from check_case_links import folder_identity
from test_case_contract import no_duplicate_keys, require

SHA = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
FIELDS = {"case_id", "title", "precondition", "steps", "expected", "priority", "case_type",
          "tags", "requirement_ids", "acceptance_criteria_ids", "functional_point_id"}


def document(raw):
    doc = json.loads(raw, object_pairs_hook=no_duplicate_keys)
    require(isinstance(doc, dict), "JSON 须为对象")
    return doc


def safe_path(path):
    require(isinstance(path, str) and path.lower().endswith(".json") and not path.startswith("-")
            and not any(ch in path for ch in "\\:\0\n\r")
            and all(x.lower() not in {"", ".", "..", ".git"} for x in path.split("/")), "用例路径无效")
    return path


def feedback_path(path):
    p = PurePosixPath(safe_path(path))
    return str(p.with_name("review.json" if p.name == "cases.json" else p.stem + ".review.json"))


class Repository:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)

    def git(self, *args):
        result = subprocess.run(["git", "--no-replace-objects", "--literal-pathspecs",
                                 "-c", "core.hooksPath=" + os.devnull, "-c", "protocol.ext.allow=never",
                                 "-C", str(self.root), *args], capture_output=True, timeout=60,
                                env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"})
        require(result.returncode == 0, f"Git {args[0]} 失败，请核对仓库、分支和读取权限")
        return result.stdout.decode("utf-8")

    def resolve(self, ref):
        require(ref and not ref.startswith("-") and ":" not in ref, "无效的输入引用")
        if not SHA.fullmatch(ref) and ref != "HEAD":
            self.git("check-ref-format", "refs/heads/" + ref)
        sha = self.git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").strip()
        require(SHA.fullmatch(sha), "无法确定提交")
        return sha

    def read(self, sha, path):
        entry = self.git("ls-tree", "-zl", sha, "--", safe_path(path))
        require(entry.startswith(("100644 blob ", "100755 blob ")), f"找不到普通文件 {path}")
        _, _, oid, size = entry.split("\t", 1)[0].split()
        require(int(size) <= 20 * 1024 * 1024, "单个输入文件超过平台的 20 MiB 上限")
        return document(self.git("cat-file", "blob", oid))

    def refs(self, source, feedback, remote, fetch):
        require(not feedback.startswith(("-", "refs/")), "反馈分支请使用实际分支名")
        self.git("check-ref-format", "refs/heads/" + feedback)
        require(source != feedback and source != "refs/heads/" + feedback, "输入和反馈分支必须分开")
        require(not fetch or remote, "--fetch 需要指定 --remote")
        if remote:
            require(remote in self.git("remote").splitlines() and not remote.startswith("-"), "需指定已有远端名称")
            names = [feedback]
            if not SHA.fullmatch(source):
                require(not source.startswith(("-", "refs/")), "请提供远端输入分支名或完整 SHA")
                self.git("check-ref-format", "refs/heads/" + source)
                names.append(source)
                source = f"refs/remotes/{remote}/{source}"
            if fetch:
                self.git("fetch", "--no-tags", "--no-recurse-submodules", "--no-write-fetch-head",
                         "--refmap=", remote, *(f"refs/heads/{n}:refs/remotes/{remote}/{n}" for n in names))
            dest = f"refs/remotes/{remote}/{feedback}"
        else:
            if not SHA.fullmatch(source) and source != "HEAD" and not source.startswith("refs/"):
                source = "refs/heads/" + source
            dest = "refs/heads/" + feedback
        return self.resolve(source), self.resolve(dest)


def load(args):
    if args.feedback_file:
        require(args.cases and not (args.repo or args.input_ref or args.feedback_branch or args.remote or args.fetch),
                "本地文件模式请提供 --cases，不混用 Git 选项")
        return (document(args.cases.read_text(encoding="utf-8")),
                document(args.feedback_file.read_text(encoding="utf-8")), None, None)
    require(args.repo and args.input_ref and args.feedback_branch and args.cases_path and not args.cases,
            "Git 模式需要 --repo --input-ref --feedback-branch --cases-path")
    repo = Repository(args.repo)
    target = feedback_path(args.cases_path)
    sha, snapshot = repo.refs(args.input_ref, args.feedback_branch, args.remote, args.fetch)
    return repo.read(sha, args.cases_path), repo.read(snapshot, target), sha, snapshot


def compare_anchor(thread, case):
    if case is None:
        return "目标用例不存在"
    if thread.get("anchor_outdated"):
        return "原锚点已变化"
    field = thread.get("field")
    if field and field not in case:
        return "目标字段不存在"
    quote = thread.get("quote")
    if not isinstance(quote, str) or not quote:
        return "缺少引用原文"
    try:
        value = json.loads(quote, object_pairs_hook=no_duplicate_keys)
    except ValueError:
        value = quote
    if field:
        same = case[field] == value
    else:
        same = isinstance(value, dict) and all(case.get(k) == value.get(k) for k in FIELDS)
    return None if same else "引用内容已变化"


def analyze(doc, feedback, sha=None, snapshot=None, *, cases_path=None, case_ids=(), status="open",
            blocking=None, input_ref=None):
    require(doc.get("schema_version") == "3.0" and isinstance(doc.get("cases"), list)
            and isinstance(doc.get("metadata"), dict), "需要 V3 用例文件")
    require(feedback.get("workflow_mode") == "case-review" and isinstance(feedback.get("comments"), list),
            "需要平台导出的 case-review 反馈")
    path = safe_path(feedback.get("cases_path"))
    require(not cases_path or cases_path == path, "反馈 cases_path 与目标用例路径不一致")
    project, module = folder_identity(path)
    require((project, module) == (feedback.get("project"), feedback.get("module")), "反馈项目或模块与目录不一致")
    if feedback.get("input_branch") and input_ref and not SHA.fullmatch(input_ref) and input_ref != "HEAD":
        require(input_ref.removeprefix("refs/heads/") == feedback["input_branch"], "反馈对应其他输入分支")
    cases = {}
    for case in doc["cases"]:
        cid = case.get("case_id") if isinstance(case, dict) else None
        require(isinstance(cid, str) and cid.strip() and cid not in cases, "用例 ID 缺失或重复")
        cases[cid] = case
    candidate = feedback.get("candidate_commit_sha")
    warnings = []
    if not sha:
        warnings.append("本地文件未核实输入提交，需核对原始路径及版本")
    elif sha != candidate:
        warnings.append("反馈候选版本与输入提交不同，需核对适用性")
    if feedback.get("import_error") or feedback.get("sync_status") not in (None, "synced"):
        warnings.append("平台同步或导入异常")
    if feedback.get("platform") and feedback["platform"] != doc["metadata"].get("platform"):
        raise ValueError("反馈平台与用例平台不一致")
    reviews = {}
    for r in feedback.get("case_reviews", []):
        require(isinstance(r, dict) and isinstance(r.get("case_id"), str)
                and r.get("status") in ("approved", "rejected", "pending")
                and r["case_id"] not in reviews, "逐条评审状态或编号无效")
        reviews[r["case_id"]] = r
    totals, groups, seen = Counter(), defaultdict(list), set()
    for t in feedback["comments"]:
        require(isinstance(t, dict) and t.get("status") in ("open", "resolved")
                and t.get("blocking") in (0, 1) and t.get("anchor_outdated") in (0, 1)
                and type(t.get("id")) is int and t["id"] not in seen
                and (t.get("case_id") is None or isinstance(t["case_id"], str))
                and (t.get("field") is None or isinstance(t["field"], str))
                and isinstance(t.get("text"), str) and isinstance(t.get("replies", []), list)
                and all(isinstance(r, dict) for r in t.get("replies", [])), "评论状态、内容或线程 ID 无效")
        seen.add(t["id"])
        cid = t.get("case_id")
        if case_ids and cid not in case_ids:
            continue
        totals[t["status"]] += 1
        if ((status != "all" and t["status"] != status)
                or (blocking is not None and t["blocking"] != blocking)):
            continue
        reason = compare_anchor(t, cases.get(cid))
        if not reason and (not sha or t.get("target_commit_sha") != sha or warnings):
            reason = "目标版本待核对"
        groups[cid].append({**t, "verification": reason or "引用与版本一致"})
    items = []
    for cid, threads in groups.items():
        threads.sort(key=lambda t: (t["status"] != "open", -int(t["blocking"]), t["id"]))
        items.append({"case_id": cid, "review": reviews.get(cid), "comments": threads})
    items.sort(key=lambda group: (not any(t["blocking"] and t["status"] == "open" for t in group["comments"]),
                                  str(group["case_id"])))
    return dict(project=project, module=module, cases_path=path, platform=doc["metadata"].get("platform"),
                feedback_version=feedback.get("feedback_version"), input_sha=sha, feedback_sha=snapshot,
                candidate_commit_sha=candidate, case_counts=feedback.get("case_counts"), totals=dict(totals),
                warnings=warnings, groups=items)


def show(result):
    print(f"{result['project']} / {result['module']} · 反馈版本 {result['feedback_version']} · {result['cases_path']}")
    print("输入", result["input_sha"] or "本地文件", "候选", result["candidate_commit_sha"])
    for msg in result["warnings"]:
        print("提示", msg)
    print("待确认", result["totals"].get("open", 0), "已解决", result["totals"].get("resolved", 0),
          "筛选后评论", sum(len(g["comments"]) for g in result["groups"]))
    for group in result["groups"]:
        print(group["case_id"] or "历史模块评论", (group["review"] or {}).get("status", "无逐条结论"))
        for t in group["comments"]:
            print(f"  #{t['id']}", "阻塞" if t["blocking"] else "建议",
                  "待确认" if t["status"] == "open" else "已解决", t["verification"],
                  t.get("author"), t.get("created_at"), t.get("field") or "整条用例", t.get("target_commit_sha"))
            print("  原文", t.get("quote"), "\n  评论", t["text"])
            for reply in t.get("replies", []):
                print("  回复", reply.get("author"), reply.get("created_at"), reply.get("text"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("repo", "feedback-file", "cases"):
        parser.add_argument("--" + key, type=Path)
    for key in ("input-ref", "feedback-branch", "cases-path", "remote"):
        parser.add_argument("--" + key)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--case-id", action="append", default=[])
    parser.add_argument("--status", choices=["open", "resolved", "all"], default="open")
    parser.add_argument("--blocking", type=int, choices=[0, 1])
    args = parser.parse_args()
    try:
        result = analyze(*load(args), cases_path=args.cases_path, case_ids=args.case_id,
                         status=args.status, blocking=args.blocking, input_ref=args.input_ref)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            show(result)
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        print(f"读取反馈失败，{exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
