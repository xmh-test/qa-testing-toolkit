#!/usr/bin/env python3
"""Offline, explicit legacy V4 renumbering. Never change the source tree or Git refs."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from case_id_map import COMMIT, SCHEMA, build_group, project_path, validate_map, verify_group
from case_numbers import valid_code
from case_v4 import json_file, key, read_v4, safe_name
from check_case_links import content_path
from check_project import Allocation, compare_history, registry_state, snapshot, validate_unique
from generate_cases import encoded
from test_case_contract import require
from v4_summary import check_summary, render, replace_ids, retired, section


def inventory(root, project):
    """Reject symlinks, submodules, device files and case-insensitive collisions before copying."""
    files, names = {}, {}
    def fail(exc):
        raise exc
    for base, dirs, entries in os.walk(project, onerror=fail):
        dirs.sort()
        for name in sorted(dirs + entries):
            path = Path(base) / name
            rel = path.relative_to(root).as_posix()
            require(not path.is_symlink() and name.lower() != ".git", f"{rel} 禁止符号链接或嵌套仓库")
            require(key(rel) not in names, f"路径冲突 {names.get(key(rel))} 与 {rel}")
            names[key(rel)] = rel
            if name in entries:
                require(path.is_file(), f"{rel} 非普通文件")
                files[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def verify_git(root, rel, sha, files):
    """Use only the frozen main tree. An exported snapshot has no Git proof."""
    if not (root / ".git").exists():
        return False
    from read_review_feedback import Repository
    from migrate_cases import digest_blob
    repo = Repository(root)
    require(repo.resolve("refs/heads/main") == sha, "输入提交与本地 main 不一致")
    tree = repo.git("ls-tree", "-rz", sha, "--", str(rel))
    tracked = set()
    for item in tree.split("\0"):
        if not item:
            continue
        head, name = item.split("\t", 1)
        mode, kind, oid = head.split()
        require(mode in ("100644", "100755") and kind == "blob" and name in files, f"{name} 缺少普通源文件")
        require(digest_blob((root / name).read_bytes(), len(oid)) == oid, f"{name} 工作内容与输入提交不一致")
        tracked.add(name)
    require(set(files) == tracked, f"存在未提交的材料 {sorted(set(files) - tracked)}")
    return True


def prepare(root, project, codes, sha, registry, history):
    rel = project_path(project.relative_to(root).as_posix())
    content_path(root, str(rel))
    require(project.is_dir(), f"找不到项目 {rel}")
    require(isinstance(codes, dict) and codes, "编码文件必须是非空的模块名到编码的 JSON 对象")
    require(isinstance(sha, str) and COMMIT.fullmatch(sha), "需要完整的 40 位输入提交")
    for name, value in codes.items():
        safe_name(name, "模块")
        valid_code(value, name)
    before = inventory(root, project)
    verified = verify_git(root, rel, sha, before)
    warnings = [] if verified else ["离线快照无 Git 元数据，输入提交需由受信任仓库独立复核"]
    if not registry and not history:
        warnings.append("仅检查当前项目，未提供历史或登记，退役编码需另行核对")
    groups, modules, candidate = [], {}, {}
    for path in sorted(project.iterdir()):
        if not (path / "module.json").is_file():
            require(not (path / "cases").is_dir(), f"{path} 缺少 module.json")
            continue
        data = read_v4(path, root)
        modules[path.name] = data
        warnings.extend(data.warnings)
        code = codes.get(path.name, data.module_code)
        if path.name in codes:
            group = build_group(rel / path.name, code, data)
            groups.append(group)
            ids = frozenset(item["new_id"] for item in group["entries"])
            candidate[path.name] = Allocation(path.name, code, len(ids), ids)
        else:
            candidate[path.name] = Allocation.from_data(path.name, data)
    recorded, reserved = registry_state(registry, project.name)
    validate_unique(candidate, reserved)
    for prior in [recorded] + [snapshot(p) for p in history]:
        compare_history(prior, candidate, registry=prior is recorded, allow_migration=True)
        for name in codes:
            require(name not in prior or not prior[name].code, f"{name} 历史已分配模块编码，禁止从 1 重新分号")
    require(not codes.keys() - modules.keys(), f"找不到 V4 模块 {sorted(codes.keys()-modules.keys())}")
    mapping = dict(schema_version=SCHEMA, input_branch="main", source_commit=sha, project=project.name,
                   modules=groups)
    validate_map(mapping)
    return rel, before, modules, mapping, warnings


def convert(root, project, codes, sha, output=None, *, registry=None, history=()):
    supplied = Path(os.path.abspath(root))
    root = supplied.resolve(strict=True)
    project = Path(os.path.abspath(project))
    if project.is_relative_to(supplied):
        project = root / project.relative_to(supplied)
    if output:
        output = Path(output).absolute()
        require(not output.exists() and not output.is_symlink(), f"{output} 已存在，拒绝覆盖")
        require(not output.resolve().is_relative_to(root), "输出必须位于源根目录外")
        require(output.parent.is_dir(), "请先准备隔离输出的上级目录")
    require(all(Path(p).absolute().name == project.name for p in history), "历史项目名不符")
    rel, before, modules, mapping, warnings = prepare(root, project, codes, sha, registry, history)
    report = dict(ready=True, project=str(rel), input_branch="main", source_commit=sha,
                  modules=[], changes=[], unresolved=[], preserved=[], warnings=warnings)
    with tempfile.TemporaryDirectory(dir=output.parent if output else None) as scratch:
        bundle = Path(scratch).resolve() / "bundle"
        tree = bundle / "tree"
        shutil.copytree(project, tree / rel, symlinks=True)
        require(inventory(tree, tree / rel) == before, "复制期间输入已变化")
        maps = {g["module"]: {e["old_id"]:e["new_id"] for e in g["entries"]} for g in mapping["modules"]}
        paths = {e["old_path"]: (e["old_id"], e["new_id"]) for g in mapping["modules"] for e in g["entries"]}
        for group in mapping["modules"]:
            name, entries = group["module"], group["entries"]
            source = modules[name]
            base = rel / name
            module = tree / base
            doc = json_file(module / "module.json")
            doc.update(module_code=group["module_code"], last_case_no=len(entries))
            (module / "module.json").write_bytes(encoded(doc))
            changes = maps[name]
            rows = [dict(row, case_id=changes[row["case_id"]]) for row in source.cases]
            # Remove only the staged old leaves first, allowing overlapping old and new namespaces.
            for item in entries:
                (tree / item["old_path"]).unlink()
            for item, row in zip(entries, rows):
                dest = tree / item["new_path"]
                with dest.open("xb") as stream:
                    stream.write(encoded(row))
                report["changes"].append(dict(module=name, old_path=item["old_path"], new_path=item["new_path"]))
            if "summary" in source.linked:
                summary = source.linked["summary"]
                require(summary.is_relative_to(project / name), f"{name} 总结不在本模块内，须核对所有权")
                target = tree / summary.relative_to(root)
                old = target.read_bytes().decode("utf-8")
                new = replace_ids(old, maps, name, report["unresolved"], report["preserved"],
                                  paths=paths, summary_dir=summary.parent.relative_to(root).as_posix())
                if section(old):
                    new = render(name, rows, source.points, new, retired(old))
                if new != old:
                    target.write_bytes(new.encode("utf-8"))
            target = read_v4(module, tree)
            verify_group(base, group, source, target)
            if "summary" in target.linked and section(target.linked["summary"].read_text(encoding="utf-8")):
                check_summary(target, target.linked["summary"])
            report["modules"].append(dict(module=name, module_code=group["module_code"],
                                          count=len(entries), last_case_no=len(entries)))
        after = inventory(tree, tree / rel)
        report["added"] = sorted(after.keys() - before.keys())
        report["removed"] = sorted(before.keys() - after.keys())
        report["modified"] = sorted(p for p in before.keys() & after.keys() if before[p] != after[p])
        report["total"] = len(report["changes"])
        require(inventory(root, project) == before, "输入已变化，请重新预检")
        if output:
            (bundle / "case-id-map.json").write_bytes(encoded(mapping))
            (bundle / "report.json").write_bytes(encoded(report))
            require(not output.exists() and not output.is_symlink(), "输出目录已存在")
            bundle.rename(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("root", "project", "codes"):
        parser.add_argument("--" + field, required=True, type=Path)
    parser.add_argument("--input-branch", choices=["main"], required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--history", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path, help="新的隔离目录。省略时只预检并回读临时结果")
    args = parser.parse_args()
    try:
        result = convert(args.root, args.project, json_file(args.codes), args.source_commit, args.output,
                         registry=args.registry, history=args.history)
    except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
        result = dict(ready=False, error=str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(not result["ready"])


if __name__ == "__main__":
    raise SystemExit(main())
