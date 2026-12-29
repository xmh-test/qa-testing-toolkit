#!/usr/bin/env python3
"""Apply verified V4 case objects to a local module. No Git operations or spreadsheets."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
from case_v4 import (FIELDS, FP, POINT_NAMES, STEP_FIELDS, check_entries, content_path, entry_metadata, json_file,
                     key, materials, no_duplicate_keys, read_v4, reference_candidates, require,
                     safe_name, validate_case)
from case_numbers import case_id, serial
from case_consistency import check_design
from check_project import Allocation, compare_history, options, registry_state, snapshot, validate_unique
from v4_summary import relocate_links, render, retired


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(data)
        if path.exists():
            tmp.chmod(path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def draft_key(row):
    # Recommendations are annotations. Changing them must never allocate another ID.
    fields = {k: v for k, v in row.items() if k in FIELDS and k != "case_id"}
    if isinstance(fields.get("steps"), list):
        fields["steps"] = [{k:v for k,v in s.items() if k in ("action", "expected")}
                           if isinstance(s, dict) else s for s in fields["steps"]]
    return json.dumps(fields, ensure_ascii=False, sort_keys=True, allow_nan=False)


def keep_extensions(old, row, cid):
    def retain(before, after, known):
        for k in before.keys() - known:
            if k in after:
                require(json.dumps(after[k], sort_keys=True) == json.dumps(before[k], sort_keys=True),
                        f"{cid} 不允许改写扩展 {k}")
            after[k] = before[k]

    retain(old, row, FIELDS)
    if any(step.keys() - STEP_FIELDS for step in old["steps"]):
        steps = row.get("steps")
        require(isinstance(steps, list) and len(steps) == len(old["steps"]),
                f"{cid} 步骤含扩展，增删步骤前须确认归属")
        require(all(isinstance(step, dict) for step in steps), f"{cid} 步骤格式无效")
        def signature(step):
            return step.get("action"), step.get("expected")

        # A reordered step must carry its own extension. Ambiguous reorders
        # should not silently move an assertion to a different expectation.
        same = [signature(s) for s in old["steps"]]
        used = set()
        row["steps"] = []
        for i, step in enumerate(steps):
            sig = signature(step)
            j = i if same[i] == sig or sig not in same else same.index(sig)
            require(j not in used and (j == i or same.count(sig) == 1), f"{cid} 请先核对步骤扩展归属")
            used.add(j)
            updated = step.copy()
            retain(old["steps"][j], updated, STEP_FIELDS)
            row["steps"].append(updated)


def retain_methods(old, row):
    """Keep omitted recommendations only for identifiable, unchanged action/result pairs."""
    def pair(step):
        return step["action"], step["expected"]

    previous = old["steps"]
    if not any("execution_methods" in step for step in previous):
        return
    steps = row["steps"]
    by_pair = defaultdict(list)
    for step in previous:
        by_pair[pair(step)].append(step.get("execution_methods"))
    unchanged = list(map(pair, previous)) == list(map(pair, steps))
    counts = Counter(map(pair, steps))
    restored = []
    for i, step in enumerate(steps):
        matches = by_pair.get(pair(step), [])
        if "execution_methods" not in step and any(value is not None for value in matches):
            if unchanged:
                methods = previous[i].get("execution_methods")
            else:
                require(len(matches) == counts[pair(step)] and all(m == matches[0] for m in matches),
                        f"{row['case_id']} 步骤 {i+1} 重复动作与预期，无法确定 execution_methods 归属，请逐步指定")
                methods = matches[0]
            if methods is not None:
                step = dict(step, execution_methods=methods)
        restored.append(step)
    row["steps"] = restored


def generate(root, project, module, cases=(), *, points=None, delete=(), history=(),
             source=None, summary=None, dry_run=False, module_code=None, registry=None,
             project_history=(), move=None):
    root = Path(root).resolve()
    name = Path(safe_name(project, "项目")) / safe_name(module, "模块")
    folder = content_path(root, name.as_posix())
    entry = folder / "module.json"
    require(not folder.exists() or folder.is_dir(), f"{folder} 需要模块目录")
    require(not entry.is_symlink(), f"{entry} 不允许符号链接")
    current = read_v4(entry, root) if entry.exists() else None
    if not current and folder.exists():
        check_entries(folder)
        require(not (folder / "cases").exists() and not (folder / "cases").is_symlink(),
                f"{folder} 已有 cases 且无入口，请核对")
    doc = json_file(entry) if current else {"schema_version": "4.0"}
    warnings = []
    siblings = snapshot(folder.parent, root, skip=module) if folder.parent.is_dir() else {}
    require(all(Path(p).absolute().name == project for p in project_history), "历史快照的项目不匹配")
    previous = [snapshot(p) for p in project_history]
    recorded, reserved = registry_state(registry, project)
    if current:
        code = current.module_code
        require(module_code is None or module_code == code,
                "已有模块不允许更换编码")
    else:
        code = options(siblings, project, module, code=module_code, registry=registry, histories=previous)
        doc.update(module_code=code, last_case_no=0)
    if not registry and not project_history:
        warnings.append("未提供项目历史或登记，仅核对现存模块，须另行确认退役编码")
    for path in history:
        old = read_v4(path)
        require(old.module_code == code and old.path.parent.parent.name == project and not old.single,
                f"{path} 历史模块编码或项目不符")
        previous.append({module: Allocation.from_data(module, old)})
    for state in (recorded, *previous):
        if module in state and state[module].code == code:
            doc["last_case_no"] = max(doc["last_case_no"], state[module].high)
    meta = doc.setdefault("metadata", {})
    artifacts = meta.setdefault("artifacts", {})
    if source is not None:
        meta["source"] = source
    target = artifacts.get("summary")
    if summary:
        require(not target or target.removeprefix("./") == summary.removeprefix("./"),
                "已有总结，请沿用入口引用")
        target = target or "./" + safe_name(summary.removeprefix("./"), "总结文件名")
    if not target:
        target = f"./{module}_测试用例总结.md"
    artifacts["summary"] = target
    entry_metadata(doc, entry)
    links = materials(root, entry, meta, warnings)
    report = links.get("summary") or content_path(root, reference_candidates(entry.relative_to(root).as_posix(), target)[0])
    require(report.is_relative_to(folder) and report != links.get("source"),
            f"{report} 总结须在模块内且不得与需求重合")
    if report.exists():
        require(summary or (current and current.linked.get("summary") == report),
                f"{report} 已有文件，请明确指定总结")
    if meta.get("source") and not links.get("source"):
        ref = meta["source"].split("；", 1)[0].strip()
        if ref and ":" not in ref and "\\" not in ref and Path(ref).suffix:
            refs = reference_candidates(entry.relative_to(root).as_posix(), ref)
            require(report not in [content_path(root, name) for name in refs], "总结须与需求来源分开")
    old_text = report.read_bytes().decode("utf-8") if report.exists() else ""
    original = {row["case_id"]: row for row in current.cases} if current else {}
    rows = original.copy()
    directories = current.points.copy() if current else {}
    inactive = retired(old_text)
    require(not inactive.intersection(original), "已删除编号与当前用例冲突，请核对总结")
    for cid in delete:
        require(cid in rows, f"删除目标 {cid} 不存在或重复")
        del rows[cid]
        inactive.add(cid)

    move = move or {}
    cases = list(cases)
    supplied = {r["case_id"] for r in cases if isinstance(r, dict) and isinstance(r.get("case_id"), str)}
    for cid, fp in move.items():
        require(cid in rows and (fp is None or isinstance(fp, str) and FP.fullmatch(fp)), f"{cid} 移动目标或用例无效")
        if cid not in supplied:
            moved_row = rows[cid].copy()
            if fp is None:
                moved_row.pop("functional_point_id", None)
            else:
                moved_row["functional_point_id"] = fp
            cases.append(moved_row)
    used = {key(v): v for v in (*original, *inactive)}
    # Replay only an exact, unique match of the business fields. Check annotations
    # and source extensions independently before any write.
    drafts = {}
    for cid, row in rows.items():
        drafts.setdefault(draft_key(row), []).append(cid)
    batch = {}
    for i, raw in enumerate(cases, 1):
        require(isinstance(raw, dict), f"输入第 {i} 条必须为对象")
        row = raw.copy()
        fp = row.get("functional_point_id")
        if "functional_point_id" in row:
            require(isinstance(fp, str) and FP.fullmatch(fp), f"第 {i} 条 functional_point_id 无效")
        if "case_id" not in row:
            signature = draft_key(row)
            matches = drafts.get(signature, [])
            require(len(matches) <= 1, f"输入第 {i} 条匹配多个既有编号 {matches}，请指定 case_id")
            if matches:
                row["case_id"] = matches[0]
            else:
                row["case_id"] = case_id(code, doc["last_case_no"] + 1)
                drafts[signature] = [row["case_id"]]
        cid = safe_name(row["case_id"], f"输入第 {i} 条 case_id")
        require(key(cid) not in batch, f"{cid} 重号，输入第 {batch.get(key(cid))}、{i} 条")
        batch[key(cid)] = i
        require(cid not in inactive, f"{cid} 是已删除编号")
        require(cid in original or key(cid) not in used, f"{cid} 与 {used.get(key(cid))} 编号冲突")
        if cid not in original:
            seq = serial(cid, code, module)
            require(seq == doc["last_case_no"] + 1,
                    f"{cid} 新增编号应为 {case_id(code, doc['last_case_no'] + 1)}，不可跳号或复用")
            doc["last_case_no"] = seq
        else:
            require(move.get(cid, original[cid].get("functional_point_id")) == fp,
                    f"{cid} 不允许隐式改变功能点或指定冲突目标")
            keep_extensions(original[cid], row, cid)
            if cid in move and fp is None:
                for name_field in POINT_NAMES:
                    row.pop(name_field, None)
        validate_case(row, f"输入第 {i} 条", new=cid not in original)
        if cid in original:
            retain_methods(original[cid], row)
            require("case_id" in raw or row["steps"] == original[cid]["steps"],
                    f"{cid} 修改步骤执行方式须明确指定 case_id")
        rows[cid] = row
        used[key(cid)] = cid
        if fp is not None:
            directories.setdefault(fp, fp)
    require(rows, "没有有效用例，不自动清空模块")
    problems, notes = check_design(rows.values(), original)
    require(not problems, "用例设计校验失败\n" + "\n".join(problems))
    warnings.extend(notes)

    candidate = {**siblings, module: Allocation(module, code, doc["last_case_no"], frozenset(rows))}
    validate_unique(candidate, reserved)
    compare_history(recorded, candidate, registry=True)
    for state in previous:
        compare_history(state, candidate)
    moves = {}
    for fp, title in (points or {}).items():
        require(fp in directories, f"功能点 {fp} 没有关联用例")
        new = safe_name(fp + "_" + safe_name(title, "功能点名称"), "功能点目录")
        old = directories[fp]
        if current and fp in current.points and new != old:
            src, dst = (folder / "cases" / item for item in (old, new))
            require(not dst.exists() and not dst.is_symlink(), f"{dst} 已存在，暂停改名")
            moves[src] = dst
        directories[fp] = new

    def destination(cid, fp):
        base = folder / "cases"
        if fp is None:
            return base / (cid + ".json")
        if cid in original and original[cid].get("functional_point_id") is not None:
            leaf = Path(*Path(current.paths[cid]).parts[2:])
        else:
            leaf = Path(cid + ".json")
        return base / directories[fp] / leaf

    writes, removed, relocated = {}, [], {}
    if not current or doc != json_file(entry):
        writes[entry] = encoded(doc)
    for cid, row in rows.items():
        fp = row.get("functional_point_id")
        dest = destination(cid, fp)
        if cid in original:
            old_fp = original[cid].get("functional_point_id")
            new_name = dest.relative_to(folder).as_posix()
            if new_name != current.paths[cid]:
                relocated[current.paths[cid]] = new_name
            if row == original[cid]:
                continue
            if fp != old_fp:
                removed.append(destination(cid, old_fp))
                require(not dest.exists() and not dest.is_symlink(), f"{dest} 目标已存在")
        else:
            require(not dest.exists() and not dest.is_symlink(), f"{dest} 目标已存在")
        writes[dest] = encoded(row)
    authored = relocate_links(old_text, report.parent.relative_to(folder).as_posix(), relocated)
    summary_text = render(module, list(rows.values()), directories, authored, inactive)
    if summary_text != old_text:
        writes[report] = summary_text.encode()
    for cid in delete:
        removed.append(destination(cid, original[cid].get("functional_point_id")))
    plan = dict(count=len(rows), ids=list(rows), write=[str(p) for p in writes],
                rename={str(a): str(b) for a, b in moves.items()}, delete=list(map(str, removed)),
                warnings=[s for s in warnings if "artifacts.summary" not in s])
    plan.update(module_code=code, last_case_no=doc["last_case_no"])
    if dry_run:
        return plan

    # Perform the whole validation first. Roll back touched files if publication fails.
    moved, undo = [], {}
    try:
        for src, dst in moves.items():
            src.rename(dst)
            moved.append((src, dst))
        for path in [*writes, *removed]:
            undo[path] = path.read_bytes() if path.exists() else None
            if path in writes:
                atomic(path, writes[path])
            else:
                path.unlink()
        checked = read_v4(entry, root)
        require({r["case_id"]: r for r in checked.cases} == rows, "写入后用例与候选不符")
        for path in removed:
            if path.stem in move and move[path.stem] is None:
                parent = path.parent
                while parent != folder / "cases" and parent.is_dir() and not any(parent.iterdir()):
                    parent.rmdir()
                    parent = parent.parent
    except Exception:
        for path, data in reversed(list(undo.items())):
            if data is None:
                path.unlink(missing_ok=True)
                for d in path.parents:
                    if d == root or not d.is_dir() or any(d.iterdir()):
                        break
                    d.rmdir()
            else:
                atomic(path, data)
        for src, dst in reversed(moved):
            dst.rename(src)
        raise
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("root", "project", "module"):
        parser.add_argument("--" + k, required=True)
    parser.add_argument("--module-code")
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--unclassify", metavar="CASE_ID", action="append", default=[],
                        help="显式取消分类，将用例移至 cases 根目录，保留当前编号")
    for k in ("put", "point", "delete", "history", "project-history", "move"):
        parser.add_argument("--" + k, action="append", default=[])
    parser.add_argument("--source")
    parser.add_argument("--summary")
    parser.add_argument("--dry-run", action="store_true")
    args = vars(parser.parse_args())
    try:
        rows, points = [], {}
        for path in args.pop("put"):
            data = json.load(sys.stdin, object_pairs_hook=no_duplicate_keys) if path == "-" else json_file(path)
            rows.extend(data if isinstance(data, list) else [data])
        for spec in args.pop("point"):
            fp, title = spec.split("=", 1)
            require(fp not in points, f"重复命名 {fp}")
            points[fp] = title
        moves = {}
        for spec in args.pop("move"):
            cid, fp = spec.split("=", 1)
            require(cid not in moves, f"重复移动 {cid}")
            moves[cid] = fp
        for cid in args.pop("unclassify"):
            require(cid not in moves, f"重复移动 {cid}")
            moves[cid] = None
        print(json.dumps(generate(cases=rows, points=points, move=moves, **args), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"生成失败，{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
