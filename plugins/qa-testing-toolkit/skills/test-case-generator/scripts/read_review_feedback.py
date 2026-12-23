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
from case_v4 import HISTORICAL_IDS, CaseSet, collect, read_v4
from check_case_links import folder_identity
from test_case_contract import no_duplicate_keys, require

SHA = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
FIELDS = {"case_id", "title", "precondition", "steps", "expected", "priority", "case_type",
          "tags", "platforms", "destructive", "backend_required", "cleanup", "requirement_ids", "acceptance_criteria_ids", "functional_point_id"}


def document(raw):
    doc = json.loads(raw, object_pairs_hook=no_duplicate_keys)
    require(isinstance(doc, dict), "JSON 须为对象")
    return doc


def safe_path(path):
    require(isinstance(path, str) and path.lower().endswith(".json") and not path.startswith("-")
            and not any(ch in path for ch in "\\:\0\n\r")
            and all(x.lower() not in {"", ".", "..", ".git"} for x in path.split("/")), "用例路径无效")
    return path


def feedback_path(path, *, v4=None):
    p = PurePosixPath(safe_path(path))
    return str(p.with_name("review.json" if p.name == "cases.json" or (p.name == "module.json" and v4 is not False) else p.stem + ".review.json"))


class Repository:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)

    def git(self, *args):
        return self.git_bytes(*args).decode("utf-8")

    def git_bytes(self, *args, stdin=None):
        result = subprocess.run(["git", "--no-replace-objects", "--literal-pathspecs",
                                 "-c", "core.hooksPath=" + os.devnull, "-c", "protocol.ext.allow=never",
                                 "-C", str(self.root), *args], input=stdin, capture_output=True, timeout=60,
                                env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"})
        require(result.returncode == 0, f"Git {args[0]} 失败，请核对仓库、分支和读取权限")
        return result.stdout

    def module_cases(self, sha, base):
        """Batch immutable blobs so reading a large module needs only a few Git calls."""
        tree = self.git("ls-tree", "-rzl", sha, "--", (base / "cases").as_posix())
        batch, total = [], 0
        for item in tree.split("\0"):
            if not item:
                continue
            head, name = item.split("\t", 1)
            mode, kind, oid, length = head.split()
            require(mode in ("100644", "100755") and kind == "blob", f"{name} 非普通文件")
            if not name.lower().endswith(".json"):
                continue
            safe_path(name)
            size = int(length)
            require(size <= 20 * 1024 * 1024, f"{name} 超过 20 MiB 上限")
            if batch and (total + size > 8 * 1024 * 1024 or len(batch) >= 1024):
                yield from self.blobs(batch)
                batch, total = [], 0
            batch.append((Path(name).relative_to(base), oid, size))
            total += size
        if batch:
            yield from self.blobs(batch)

    def blobs(self, batch):
        ids = "".join(oid + "\n" for _, oid, _ in batch).encode("ascii")
        raw = self.git_bytes("cat-file", "--batch", stdin=ids)
        offset = 0
        for path, oid, size in batch:
            head = f"{oid} blob {size}\n".encode("ascii")
            require(raw.startswith(head, offset), f"{path} Git 对象读取不完整")
            offset += len(head)
            end = offset + size
            require(raw[end:end+1] == b"\n", f"{path} Git 对象长度不符")
            try:
                yield path, document(raw[offset:end].decode("utf-8"))
            except ValueError as exc:
                raise ValueError(f"{path} JSON 读取失败，{exc}") from exc
            offset = end + 1
        require(offset == len(raw), "Git 批量读取结果不一致")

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


def module_document(data):
    # Internal snapshot only. Do not write a second aggregate JSON.
    return dict(schema_version=data.version, metadata=data.metadata, cases=data.cases)


def git_cases(repo, sha, path, doc):
    entry = Path(path)
    require(entry.name == "module.json", "V4 反馈需指定模块入口 module.json")
    base = entry.parent
    data = CaseSet.from_entry(doc, entry)
    return collect(repo.module_cases(sha, base), base, data)


def git_module(repo, sha, path, doc):
    return module_document(git_cases(repo, sha, path, doc))


def mapped_input(args):
    """Require independent Git proof. Never let a field in a feedback file enable aliases."""
    from case_id_map import COMMIT, content_sha256, validate_map, verify_group
    from case_v4 import json_file

    require(args.repo and args.input_ref in ("main", "refs/heads/main") and args.cases_path
            and bool(args.feedback_file) != bool(args.feedback_branch)
            and not (args.remote or args.fetch or args.cases),
            "编号对照须使用本地 --repo --input-ref main --cases-path 和反馈文件或反馈分支")
    mapping = json_file(args.id_map)
    project_dir = validate_map(mapping)
    path = safe_path(args.cases_path)
    base = PurePosixPath(path).parent
    require(base.parent == project_dir and path == str(base / "module.json"), "对照与目标项目、模块入口不一致")
    group = next((g for g in mapping["modules"] if g["module"] == base.name), None)
    require(group, f"对照未包含目标模块 {base}")
    repo = Repository(args.repo)
    if args.feedback_file:
        sha, snapshot = repo.resolve("refs/heads/main"), None
        feedback = document(args.feedback_file.read_text(encoding="utf-8"))
    else:
        sha, snapshot = repo.refs("main", args.feedback_branch, None, False)
        feedback = repo.read(snapshot, feedback_path(path))
    require(feedback.get("input_branch") == mapping["input_branch"]
            and feedback.get("cases_path") == path and feedback.get("project") == mapping["project"]
            and feedback.get("module") == base.name, "反馈与对照的分支、项目、模块或路径不符")
    source = mapping["source_commit"]
    repo.git("merge-base", "--is-ancestor", source, sha)
    old = git_cases(repo, source, path, repo.read(source, path))
    current = git_cases(repo, sha, path, repo.read(sha, path))
    verify_group(base, group, old, current)
    by_source = {e["old_id"]: e for e in group["entries"]}
    by_target = {e["new_id"]: e for e in group["entries"]}
    revisions = {}

    def revision(commit):
        require(isinstance(commit, str) and COMMIT.fullmatch(commit), "缺少有效的反馈目标提交")
        if commit not in revisions:
            repo.git("merge-base", "--is-ancestor", commit, sha)
            data = (old if commit == source else current if commit == sha else
                    git_cases(repo, commit, path, repo.read(commit, path)))
            if data.module_code is None:
                repo.git("merge-base", "--is-ancestor", commit, source)
            else:
                repo.git("merge-base", "--is-ancestor", source, commit)
                require(data.module_code == group["module_code"], "反馈修订的模块编码不符")
            revisions[commit] = (data.module_code, {r["case_id"]: (str(base / data.paths[r["case_id"]]),
                                                             content_sha256(r)) for r in data.cases})
        return revisions[commit]

    candidate = feedback.get("candidate_commit_sha")
    code, index = revision(candidate)
    verified, checked_targets = {}, set()
    evidence = {row["case_id"]: row for row in old.cases}
    for kind in ("comments", "case_reviews"):
        items = feedback.get(kind, [])
        require(isinstance(items, list), "反馈需要评论和评审数组")
        for item in items:
            require(isinstance(item, dict), "反馈记录无效")
            cid = item.get("case_id")
            if cid is None and kind == "comments":
                continue
            require(isinstance(cid, str), "反馈用例编号无效")
            pair = (by_target if code else by_source).get(cid)
            require(pair and index.get(cid) == (pair["new_path" if code else "old_path"], pair["content_sha256"]),
                    f"{base}/{cid} 候选编号、路径或内容不一致")
            target = item.get("target_commit_sha", candidate if kind == "case_reviews" else None)
            tagged, rows = revision(target)
            if target not in checked_targets:
                repo.git("merge-base", "--is-ancestor", target, candidate)
                checked_targets.add(target)
            original = pair["new_id" if tagged else "old_id"]
            require(rows.get(original) == (pair["new_path" if tagged else "old_path"], pair["content_sha256"]),
                    f"{base}/{original} 反馈目标编号、路径或内容不一致")
            if kind == "comments":
                require(type(item.get("id")) is int, "评论缺少编号")
                # Verify the exact historical quote in memory, expose only the current identifier.
                verified[item["id"]] = dict(evidence[pair["old_id"]], case_id=original)
            item["case_id"] = pair["new_id"]
    return module_document(current), feedback, sha, snapshot, verified


def load(args):
    if args.id_map:
        return mapped_input(args)
    if args.feedback_file:
        require(args.cases and not (args.repo or args.input_ref or args.feedback_branch or args.remote or args.fetch),
                "本地文件模式请提供 --cases，不混用 Git 选项")
        feedback = document(args.feedback_file.read_text(encoding="utf-8"))
        entry = args.cases.absolute()
        if entry.is_dir():
            entry /= "module.json"
        doc = document(entry.read_text(encoding="utf-8"))
        if doc.get("schema_version") == "4.0":
            path = safe_path(feedback.get("cases_path"))
            require(entry.name == "module.json" and entry.parts[-3:] == PurePosixPath(path).parts[-3:],
                    "本地 V4 路径与反馈项目或模块不一致")
            doc = module_document(read_v4(entry, entry.parents[2]))
        return doc, feedback, None, None
    require(args.repo and args.input_ref and args.feedback_branch and args.cases_path and not args.cases,
            "Git 模式需要 --repo --input-ref --feedback-branch --cases-path")
    repo = Repository(args.repo)
    if args.input_ref == "HEAD" and not args.remote:
        branch = repo.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        args.input_ref = branch if branch != "HEAD" else repo.resolve("HEAD")
    sha, snapshot = repo.refs(args.input_ref, args.feedback_branch, args.remote, args.fetch)
    doc = repo.read(sha, args.cases_path)
    v4 = doc.get("schema_version") == "4.0"
    if v4:
        doc = git_module(repo, sha, args.cases_path, doc)
    target = feedback_path(args.cases_path, v4=v4)
    return doc, repo.read(snapshot, target), sha, snapshot


def quote_field(row, field, v4):
    """Compare V4 source fields with the platform's expanded JSON representation."""
    if not v4:
        return row.get(field)
    if field in {"tags", "cleanup", "requirement_ids", "acceptance_criteria_ids"}:
        return row.get(field, [])
    value = row.get(field)
    if field == "platforms" and isinstance(value, list) and all(isinstance(v, str) for v in value):
        return sorted(value)
    return value


def compare_anchor(thread, case):
    if case is None:
        return "目标用例不存在"
    if thread.get("anchor_outdated"):
        return "原锚点已变化"
    field = thread.get("field")
    v4 = isinstance(case.get("steps"), list) and "platforms" in case
    step = re.fullmatch(r"steps\[(\d+)\](?:\.(action|expected))?", field or "")
    if step:
        steps = case.get("steps")
        index = int(step[1])
        if not isinstance(steps, list) or index >= len(steps):
            return "目标步骤不存在"
        target = steps[index]
        if step[2]:
            target = target[step[2]]
    elif field:
        target = quote_field(case, field, v4)
        if field not in FIELDS or target is None:
            return "目标字段不存在"
    quote = thread.get("quote")
    if quote is None or quote == "":
        return "缺少引用原文"
    value = quote
    if isinstance(quote, str):
        try:
            value = json.loads(quote, object_pairs_hook=no_duplicate_keys)
        except ValueError:
            pass
    if field:
        if field == "platforms" and v4:
            value = quote_field({field: value}, field, v4)
        same = (type(target) is type(value) and target == value) or (
            isinstance(target, str) and target == quote)
    else:
        same = isinstance(value, dict) and all(
            quote_field(case, k, v4) == quote_field(value, k, v4) for k in FIELDS)
    return None if same else "引用内容已变化"


def current_record(record):
    # Preserve historical quotes and text verbatim, never surface a second identity.
    return {k: v for k, v in record.items() if k not in HISTORICAL_IDS and k != "original_path"}


def analyze(doc, feedback, sha=None, snapshot=None, verified=None, *, cases_path=None, case_ids=(), status="open",
            blocking=None, input_ref=None):
    require(doc.get("schema_version") in ("3.0", "4.0") and isinstance(doc.get("cases"), list)
            and isinstance(doc.get("metadata"), dict), "需要 V3 汇总文件或 V4 模块")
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
    if doc["schema_version"] == "4.0" and (
            not feedback.get("input_branch") or not input_ref or SHA.fullmatch(input_ref)):
        warnings.append("缺少可核对的输入分支，不能确认评论适用范围")
    if not sha:
        warnings.append("本地文件未核实输入提交，需核对原始路径及版本")
    elif sha != candidate and verified is None:
        warnings.append("反馈候选版本与输入提交不同，需核对适用性")
    if feedback.get("import_error") or feedback.get("sync_status") not in (None, "synced"):
        warnings.append("平台同步或导入异常")
    if doc["schema_version"] == "3.0" and feedback.get("platform") and feedback["platform"] != doc["metadata"].get("platform"):
        raise ValueError("反馈平台与用例平台不一致")
    reviews = {}
    for r in feedback.get("case_reviews", []):
        require(isinstance(r, dict) and isinstance(r.get("case_id"), str)
                and r.get("status") in ("approved", "rejected", "pending")
                and r["case_id"] not in reviews, "逐条评审状态或编号无效")
        reviews[r["case_id"]] = current_record(r)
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
        evidence = verified.get(t["id"]) if verified is not None else None
        reason = compare_anchor(t, evidence or cases.get(cid))
        if not reason and (not sha or (not evidence and t.get("target_commit_sha") != sha) or warnings):
            reason = "目标版本待核对"
        success = "引用与换号版本一致" if evidence else "引用与版本一致"
        groups[cid].append({**current_record(t), "verification": reason or success})
    items = []
    for cid, threads in groups.items():
        threads.sort(key=lambda t: (t["status"] != "open", -int(t["blocking"]), t["id"]))
        items.append({"case_id": cid, "review": reviews.get(cid), "comments": threads})
    items.sort(key=lambda group: (not any(t["blocking"] and t["status"] == "open" for t in group["comments"]),
                                  str(group["case_id"])))
    return dict(project=project, module=module, cases_path=path, input_branch=feedback.get("input_branch"),
                platform=doc["metadata"].get("platform"),
                feedback_version=feedback.get("feedback_version"), input_sha=sha, feedback_sha=snapshot,
                candidate_commit_sha=candidate, case_counts=feedback.get("case_counts"), totals=dict(totals),
                warnings=warnings, groups=items)


def show(result):
    print(f"{result['project']} / {result['module']} · 反馈版本 {result['feedback_version']} · {result['cases_path']}")
    print("输入分支", result["input_branch"] or "待核对", "反馈分支", result["feedback_branch"] or "本地文件")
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
    for key in ("repo", "feedback-file", "cases", "id-map"):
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
        result["feedback_branch"] = args.feedback_branch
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
