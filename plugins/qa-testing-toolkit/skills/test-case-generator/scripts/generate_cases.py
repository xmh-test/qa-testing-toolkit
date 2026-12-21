#!/usr/bin/env python3
"""Apply verified V4 case objects to a local module. No Git operations or spreadsheets."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.dont_write_bytecode = True
from case_v4 import (FIELDS, FP, entry_metadata, is_v3, json_file, key, legacy_entries,
                     materials, read_v4, safe_name, validate_case)
from check_case_links import content_path, reference_candidates
from test_case_contract import no_duplicate_keys, require
from v4_summary import render, retired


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


def historical_ids(paths):
    ids = set()
    for path in paths:
        path = Path(path)
        source = json_file(path) if path.is_file() else {}
        if is_v3(source):
            ids.update(item["case_id"] for item in source["cases"])
        else:
            old = read_v4(path)
            ids.update(old.paths)
            if old.linked.get("summary"):
                ids.update(retired(old.linked["summary"].read_text(encoding="utf-8")))
    for cid in ids:
        safe_name(cid, "历史 case_id")
    return ids


def next_id(fp, used):
    stem = "TC-" + fp.replace("-", "") + "-"
    nums = [int(i[len(stem):]) for i in used
            if i.casefold().startswith(stem.casefold()) and i[len(stem):].isdecimal()]
    return f"{stem}{max(nums, default=0) + 1:03}"


def draft_key(row):
    fields = {k: v for k, v in row.items() if k != "case_id"}
    return json.dumps(fields, ensure_ascii=False, sort_keys=True, allow_nan=False)


def generate(root, project, module, cases=(), *, points=None, delete=(), history=(),
             source=None, summary=None, dry_run=False):
    root = Path(root).resolve()
    name = Path(safe_name(project, "项目")) / safe_name(module, "模块")
    folder = content_path(root, name.as_posix())
    entry = folder / "module.json"
    require(not folder.exists() or folder.is_dir(), f"{folder} 需要模块目录")
    if folder.exists():
        require(not list(legacy_entries(folder)), f"{folder} 已有 V3，必须显式迁移")
    require(not entry.is_symlink(), f"{entry} 不允许符号链接")
    current = read_v4(entry, root) if entry.exists() else None
    if not current and folder.exists():
        require(not (folder / "cases").exists() and not (folder / "cases").is_symlink(),
                f"{folder} 已有 cases 且无入口，请核对")
    doc = json_file(entry) if current else {"schema_version": "4.0"}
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
    warnings = []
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
    inactive = retired(old_text) | (historical_ids(history) - original.keys())
    require(not inactive.intersection(original), "已删除编号与当前用例冲突，请核对总结")
    for cid in delete:
        require(cid in rows, f"删除目标 {cid} 不存在或重复")
        del rows[cid]
        inactive.add(cid)

    used = {key(v): v for v in (*original, *inactive)}
    # Never match a draft by title or a subset of its fields. Replaying identical
    # complete content is safe only if there is a single matching ID.
    drafts, high, following = {}, {}, {}
    for cid, row in rows.items():
        drafts.setdefault(draft_key(row), []).append(cid)
    for cid in used.values():
        match = re.fullmatch(r"TC-FP([0-9]+)-([0-9]+)", cid, re.I)
        if match:
            fp = "FP-" + match[1]
            high[fp] = max(high.get(fp, 0), int(match[2]))
    following.update(high)
    batch = {}
    for i, raw in enumerate(cases, 1):
        require(isinstance(raw, dict), f"输入第 {i} 条必须为对象")
        row = raw.copy()
        fp = row.get("functional_point_id")
        require(isinstance(fp, str) and FP.fullmatch(fp), f"第 {i} 条 functional_point_id 无效")
        if "case_id" not in row:
            signature = draft_key(row)
            matches = drafts.get(signature, [])
            require(len(matches) <= 1, f"输入第 {i} 条匹配多个既有编号 {matches}，请指定 case_id")
            if matches:
                row["case_id"] = matches[0]
            else:
                row["case_id"] = f"TC-{fp.replace('-', '')}-{following.get(fp, 0)+1:03}"
                drafts[signature] = [row["case_id"]]
        cid = safe_name(row["case_id"], f"输入第 {i} 条 case_id")
        require(key(cid) not in batch, f"{cid} 重号，输入第 {batch.get(key(cid))}、{i} 条")
        batch[key(cid)] = i
        require(cid not in inactive, f"{cid} 是已删除编号")
        require(cid in original or key(cid) not in used, f"{cid} 与 {used.get(key(cid))} 编号冲突")
        number = re.fullmatch("TC-" + fp.replace("-", "") + r"-(\d+)", cid, re.I)
        if number:
            seq = int(number[1])
            require(cid in original or seq > high.get(fp, 0), f"{cid} 新增编号须高于已有序列")
            following[fp] = max(following.get(fp, 0), seq)
        if cid in original:
            require(original[cid]["functional_point_id"] == fp, f"{cid} 不允许隐式改变功能点")
            for field, value in original[cid].items():
                if field not in FIELDS:
                    row.setdefault(field, value)
        validate_case(row, f"输入第 {i} 条", new=cid not in original)
        rows[cid] = row
        used[key(cid)] = cid
        directories.setdefault(fp, fp)
    require(rows, "没有有效用例，不自动清空模块")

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

    writes = {}
    if not current or doc != json_file(entry):
        writes[entry] = encoded(doc)
    for cid, row in rows.items():
        fp = row["functional_point_id"]
        if cid in original:
            if row == original[cid]:
                continue
            parts = Path(current.paths[cid]).parts
            dest = folder / "cases" / directories[fp] / Path(*parts[2:])
        else:
            dest = folder / "cases" / directories[fp] / (cid + ".json")
            require(not dest.exists() and not dest.is_symlink(), f"{dest} 目标已存在")
        writes[dest] = encoded(row)
    summary_text = render(module, list(rows.values()), directories, old_text, inactive)
    if summary_text != old_text:
        writes[report] = summary_text.encode()
    removed = []
    for cid in delete:
        parts = Path(current.paths[cid]).parts
        removed.append(folder / "cases" / directories[parts[1].partition("_")[0]] / Path(*parts[2:]))
    plan = dict(count=len(rows), ids=list(rows), write=[str(p) for p in writes],
                rename={str(a): str(b) for a, b in moves.items()}, delete=list(map(str, removed)),
                warnings=[s for s in warnings if "artifacts.summary" not in s])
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
    for k in ("put", "point", "delete", "history"):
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
        print(json.dumps(generate(cases=rows, points=points, **args), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"生成失败，{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
