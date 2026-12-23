#!/usr/bin/env python3
"""Preflight one V3 module and optionally materialize a verified V4 copy in a fresh directory."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from case_v4 import FP, is_v3, json_file, materials, read_v4, safe_name, sorted_rows, walk_files
from check_case_links import content_path
from legacy_v3 import preview
from test_case_contract import require
from case_numbers import case_id
from check_project import Allocation, options, snapshot, validate_unique
from v4_summary import check_summary, render, replace_ids


def digest(data):
    return sha256(data).hexdigest()


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def locate(root, source):
    source = Path(os.path.abspath(source))
    rel = source.relative_to(root)
    content_path(root, rel.as_posix())
    require(rel.parts, "请选择项目下的模块")
    n = 3 if re.fullmatch(r"(?:[0-9]+-)?test_cases", rel.parts[0]) else 2
    require(len(rel.parts) >= n, "请提供项目和模块目录下的 V3 文件或其模块目录")
    module = root.joinpath(*rel.parts[:n])
    require(module.is_dir() and (source == module or source.is_file()), f"{source} 无此模块或文件")
    for name in module.relative_to(root).parts:
        safe_name(name, "模块路径")
    found = []
    for path in walk_files(module):
        if path.name == "module.json":
            found.append(path)
            continue
        try:
            if is_v3(json_file(path)):
                found.append(path)
        except ValueError:
            if source == path or path.name == "cases.json":
                raise
    require(len(found) == 1 and (source == module or source == found[0]),
            f"{module} 需要唯一 V3 入口，候选 {list(map(str, found))}")
    return found[0], module


def point_names(text):
    """Read only unambiguous ID/name table headings. Never parse prose or guess from a title."""
    columns = None
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            columns = None
            continue
        cells = [s.strip() for s in line.strip().strip("|").split("|")]
        ids = [i for i, h in enumerate(cells) if h in ("功能点编号", "功能点 ID", "功能点ID", "编号")]
        names = [i for i, h in enumerate(cells) if h in ("功能点名称", "功能点", "用户目标")]
        if len(ids) == len(names) == 1:
            columns = (ids[0], names[0])
        elif columns and len(cells) > max(columns):
            fp, name = (cells[i] for i in columns)
            if FP.fullmatch(fp) and name not in ("", "—", "-", "待确认"):
                yield fp, name


def inspect(root, source, *, input_ref=None, names=None, module_code=None, registry=None, allow_unclassified=False):
    path, module = locate(root, source)
    rel = module.relative_to(root)
    src = path.relative_to(root).as_posix()
    original = path.read_bytes()
    check = preview(path, allow_unclassified=allow_unclassified)
    doc = check["raw"]
    meta = doc["metadata"]
    warnings, errors = check["warnings"], check["errors"]
    raw_ids = [c["case_id"] for c in doc["cases"]
               if isinstance(c, dict) and isinstance(c.get("case_id"), str) and c["case_id"].strip()]
    rows = sorted_rows(check["cases"])
    valid_ids = [r["case_id"] for r in rows]
    report = dict(root=str(root), input_ref=input_ref, source_commit=None, source=src, module=rel.as_posix(),
                  total=check["total"], valid=len(rows), invalid=check["invalid"], priorities=check["priorities"],
                  input_ids=sorted(set(raw_ids)), valid_ids=valid_ids,
                  unresolved_ids=sorted(set(raw_ids) - set(valid_ids)), extensions=check["extensions"],
                  warnings=warnings, errors=errors, materials={}, files={}, changes=[], hashes={src:digest(original)})

    def issue(file, field, value, reason):
        errors.append(dict(file=str(file), field=field, location=field, value=value, reason=str(reason)))

    dest_meta = {}
    if meta.get("source"):
        dest_meta["source"] = meta["source"]
    linked = {}
    try:
        require(isinstance(meta.get("artifacts", {}), dict), "metadata.artifacts 应为对象")
        linked = materials(root, path, meta, warnings)
    except ValueError as exc:
        issue(path, "metadata", meta, exc)
    blobs = {src:original}
    targets, labels = {}, {}
    fp_ids = {row["functional_point_id"] for row in rows if "functional_point_id" in row}
    for kind in ("summary", "source"):
        file = linked.get(kind)
        if not file:
            continue
        name = file.relative_to(root).as_posix()
        raw = blobs[name] = file.read_bytes()
        report["hashes"][name] = digest(raw)
        report["materials"][kind] = name
        require(file != path, f"{file} 引用了原用例文件自身")
        if kind == "summary":
            dest_meta["artifacts"] = {"summary": "./" + safe_name(file.name, "总结文件名")}
        else:
            # Keep a repository-relative target valid when the old aggregate lived in a subdirectory.
            if path.parent != module:
                ref = Path(os.path.relpath(file, module)).as_posix()
                suffix = meta["source"].partition("；")[1:]
                dest_meta["source"] = ("" if ref.startswith("../") else "./") + ref + "".join(suffix)
            targets[Path(name)] = raw
        try:
            for fp, title in point_names(raw.decode("utf-8")):
                if fp in fp_ids:
                    labels.setdefault(fp, set()).add(title)
        except UnicodeDecodeError:
            if kind == "summary":
                issue(file, "summary", name, "总结必须为 UTF-8 文本")
            else:
                warnings.append(f"{name} 以原始字节保留，不从二进制材料提取名称")

    if input_ref:
        from read_review_feedback import Repository
        repo = Repository(root)
        sha = report["source_commit"] = repo.resolve(input_ref)
        for name, raw in blobs.items():
            oid = repo.git("rev-parse", "--verify", "--end-of-options", sha + ":" + name).strip()
            expected = digest_blob(raw, len(oid))
            require(oid == expected, f"{name} 工作文件与 {sha} 不一致，请重新固定输入")
    else:
        warnings.append("本地文件预检，未核实 Git 来源提交")

    explicit = json_file(names) if names else {}
    require(isinstance(explicit, dict) and set(explicit) <= fp_ids, "名称映射只能包含本模块可转换的功能点编号")
    points = {}
    for fp in sorted(fp_ids):
        values = labels.get(fp, set())
        if len(values) > 1 and fp not in explicit:
            issue(path, "functional_point_id", sorted(values), f"{fp} 功能点名称有歧义，请提供已确认名称")
        title = explicit.get(fp, next(iter(values)) if len(values) == 1 else None)
        if fp in explicit and values - {str(title)}:
            warnings.append(f"{fp} 已确认名称优先，原材料名称 {sorted(values)}")
        if title is None and fp not in explicit:
            warnings.append(f"{fp} 没有可靠名称，暂用编号目录")
            points[fp] = fp
        else:
            points[fp] = safe_name(fp + "_" + safe_name(title, "功能点名称"), "功能点目录")
    report["points"] = points
    report["metadata_changes"] = {"removed":sorted(meta.keys() - dest_meta.keys()),
                                  "references":dest_meta}
    by_id = {c["case_id"]:(i, c) for i, c in enumerate(doc["cases"])
             if isinstance(c, dict) and isinstance(c.get("case_id"), str)}
    siblings = snapshot(module.parent, root, skip=module.name)
    code = options(siblings, module.parent.name, module.name, code=module_code, registry=registry)
    if not registry:
        warnings.append("未提供项目登记，须另行核对历史退役编码")
    changes = {cid:case_id(code, i) for i, cid in enumerate(valid_ids, 1)}
    report.update(module_code=code, last_case_no=len(rows), id_changes=changes,
                  output_ids=list(changes.values()), unresolved=[])
    validate_unique({**siblings, module.name:Allocation(module.name, code, len(rows), frozenset(changes.values()))})
    payload = {"schema_version":"4.0", "metadata":dest_meta, "module_code":code, "last_case_no":len(rows)}
    require(rel / "module.json" not in targets, "需求文件与模块入口冲突")
    targets[rel / "module.json"] = encoded(payload)
    rows = [row.copy() for row in rows]
    for row in rows:
        old_id = row["case_id"]
        i, old = by_id[old_id]
        cid = row["case_id"] = changes[old_id]
        dest = rel / "cases" / points.get(row.get("functional_point_id"), "") / (cid + ".json")
        require(dest not in targets, f"{dest} 用例和材料路径冲突")
        targets[dest] = encoded(row)
        report["files"][cid] = dest.as_posix()
        changed = [k for k in sorted(old.keys() | row.keys()) if old.get(k) != row.get(k) or (k in old) != (k in row)]
        report["changes"].append(dict(case_id=cid, old_id=old_id, index=i, format_fields=changed,
                                      steps=len(row["steps"]), path=dest.as_posix()))
    if not errors and "summary" in linked:
        dest = rel / linked["summary"].name
        require(dest not in targets, f"{dest} 总结与其他材料冲突")
        old = blobs[report["materials"]["summary"]].decode("utf-8")
        old = replace_ids(old, {module.name:changes}, module.name, report["unresolved"])
        targets[dest] = render(module.name, rows, points, old).encode()
    report["planned_hashes"] = {p.as_posix():digest(raw) for p, raw in targets.items()}
    report["ready"] = not errors
    require(all((root / name).read_bytes() == raw for name, raw in blobs.items())
            and doc == json.loads(original), "预检期间输入已变化")
    return report, targets, rows


def digest_blob(content, length):
    import hashlib
    algorithm = "sha256" if length == 64 else "sha1"
    return hashlib.new(algorithm, f"blob {len(content)}\0".encode() + content).hexdigest()


def write_copy(root, output, report, targets, rows):
    require(report["ready"] and rows, "预检未通过，暂停转换")
    output = output.absolute()
    require(not output.exists() and not output.is_symlink(), f"{output} 输出必须为新目录")
    require(not output.resolve().is_relative_to(root), "临时输出必须位于输入根目录之外")
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        stage = Path(scratch).resolve() / "candidate"
        for rel, data in targets.items():
            path = stage / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
        got = read_v4(stage / report["module"], stage)
        require(set(got.linked) == set(report["materials"]), "回读后关联文件与原材料不一致")
        if got.linked.get("summary"):
            check_summary(got, got.linked["summary"])
        expected = {c["case_id"]:c for c in rows}
        actual = {c["case_id"]:c for c in got.cases}
        require(expected == actual and set(expected) == set(report["output_ids"])
                and set(report["input_ids"]) == set(report["id_changes"])
                and len(expected) == len(report["input_ids"]), "回读发现 ID 或内容差异")
        for cid, path in got.paths.items():
            require((Path(report["module"]) / path).as_posix() == report["files"][cid], f"{cid} 路径不符")
        require(all(digest((root / p).read_bytes()) == val for p, val in report["hashes"].items()),
                "校验期间原始材料已变化，暂停输出")
        require(not output.exists() and not output.is_symlink(), f"{output} 输出目录已存在")
        stage.rename(output)
    report.update(output=str(output), read_back=len(actual), missing_ids=[], added_ids=[], content_differences=[])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="V3 汇总文件或模块目录")
    parser.add_argument("--root", type=Path, required=True, help="包含项目的输入内容根目录")
    parser.add_argument("--allow-unclassified", action="store_true", help="确认将未填功能点的旧用例直接放在 cases 下")
    parser.add_argument("--module-code")
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--input-ref", help="可选，核对本地 Git 分支或完整提交")
    parser.add_argument("--point-names", type=Path, help="已确认的功能点编号到名称的 JSON 对象")
    parser.add_argument("--precheck", type=Path, help="转换时必须提供同一来源的预检报告")
    parser.add_argument("--output", type=Path, help="输入根目录外不存在的新目录，默认仅预检")
    parser.add_argument("--report", type=Path, help="保存到输入根目录外的新文件，默认仅输出 JSON")
    args = parser.parse_args()
    report = dict(source=str(args.source), errors=[], ready=False)
    try:
        root = args.root.resolve(strict=True)
        require(root.is_dir(), "输入根目录无效")
        if args.report:
            require(not args.output or args.report.resolve() != args.output.resolve(), "报告路径与输出冲突")
            require(not args.report.resolve().is_relative_to(root) and not args.report.exists()
                    and not args.report.is_symlink(), "报告须为输入根目录外的新文件")
        try:
            report, targets, rows = inspect(root, args.source, input_ref=args.input_ref,
                                                names=args.point_names, module_code=args.module_code,
                                                registry=args.registry, allow_unclassified=args.allow_unclassified)
            if args.output and report["ready"]:
                require(args.precheck is not None, "转换前请先预检，使用 --precheck 指定报告")
                old = json_file(args.precheck)
                require(all(old.get(k) == v for k, v in report.items()),
                        "预检与当前来源、材料或转换计划不一致，请重新预检")
                write_copy(root, args.output, report, targets, rows)
            elif args.precheck and not args.output:
                raise ValueError("--precheck 需与 --output 一起使用")
        except (ValueError, OSError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
            report["ready"] = False
            report["errors"].append(dict(file=str(args.source), field="module", reason=str(exc)))
        if args.report:
            with args.report.open("xb") as stream:
                stream.write(encoded(report))
    except (OSError, ValueError) as exc:
        report["ready"] = False
        report["errors"].append(dict(file=str(args.source), field="report", reason=str(exc)))
    sys.stdout.buffer.write(encoded(report))
    return int(not report["ready"])


if __name__ == "__main__":
    raise SystemExit(main())
