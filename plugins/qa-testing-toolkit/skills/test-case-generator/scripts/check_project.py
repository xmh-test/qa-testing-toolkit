#!/usr/bin/env python3
"""Read-only, project-scoped checks over explicitly supplied offline snapshots."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from case_numbers import numbering, serial, suggest, valid_code
from case_v4 import (PLATFORM_TAGS, ROOT_WRAPPER, check_entries, content_path, json_file,
                     key, read_v4, require, safe_name)


@dataclass(frozen=True)
class Allocation:
    name: str
    code: str
    high: int
    ids: frozenset

    @classmethod
    def from_data(cls, name, data):
        return cls(name, data.module_code, data.last_case_no, frozenset(data.paths))


def boundary(project):
    return (project.parent.parent if ROOT_WRAPPER.fullmatch(project.parent.name)
            else project.parent)


def project_modules(project, root, *, skip=None, module=None, errors=None):
    """Validate the same inputs for scanning and project-wide numbering checks."""
    content_path(root, project.relative_to(root).as_posix())
    require(project.is_dir(), f"{project} 需要项目目录")
    for child in sorted(project.iterdir()):
        if child.name == skip or (module and child.name != module) or child.name.startswith("."):
            continue
        try:
            require(not child.is_symlink(), f"{child} 禁止符号链接")
            if not child.is_dir():
                continue
            entry = child / "module.json"
            require(not entry.is_symlink(), f"{entry} 禁止符号链接")
            if not entry.is_file():
                require(not (child / "cases").exists(), f"{child} 缺少 module.json")
                check_entries(child)
                continue
            data = read_v4(entry, root)
        except (OSError, ValueError) as exc:
            if errors is None:
                raise
            errors.append(dict(path=str(child), error=str(exc)))
            continue
        yield child.name, data


def snapshot(project, root=None, *, skip=None):
    project = Path(project).absolute()
    root = Path(root).resolve(strict=True) if root else boundary(project)
    return {name: Allocation.from_data(name, data)
            for name, data in project_modules(project, root, skip=skip)}


def project_folders(root):
    for top in sorted(root.iterdir()):
        if top.name.startswith(".") or top.is_symlink() or not top.is_dir():
            continue
        if ROOT_WRAPPER.fullmatch(top.name):
            yield from sorted(top.iterdir())
        else:
            yield top


def discover(root, project=None, module=None, platform=None):
    """Inventory all matching modules. Never select a duplicate by traversal order."""
    root = Path(root).resolve(strict=True)
    require(root.is_dir(), "扫描根目录无效")
    rows, errors, seen = {}, [], {}
    for folder in project_folders(root):
        if folder.name.startswith(".") or (project and folder.name != project):
            continue
        if folder.is_symlink() or not folder.is_dir() or (folder / ".git").exists():
            continue
        try:
            for name, data in project_modules(folder, root, module=module, errors=errors):
                identity = (key(folder.name), key(name))
                entry = data.path.relative_to(root).as_posix()
                if identity in seen:
                    rows.pop(identity, None)
                    errors.append(dict(path=entry, error=f"存在多个入口：{seen[identity]} 与 {entry}"))
                    continue
                seen[identity] = entry
                platforms = data.platforms
                if platform and platform not in platforms:
                    continue
                rows[identity] = dict(project=folder.name, module=name, version=data.version,
                                      current=entry, platforms=platforms, count=len(data.cases),
                                      module_code=data.module_code, last_case_no=data.last_case_no,
                                      warnings=data.warnings, materials={
                                          k: v.relative_to(root).as_posix() for k, v in data.linked.items()
                                      })
        except (ValueError, OSError) as exc:
            errors.append(dict(path=str(folder), error=str(exc)))
    return dict(ok=bool(rows) and not errors, modules=list(rows.values()), errors=errors)


def registry_state(path, project):
    if not path:
        return {}, set()
    doc = json_file(path)
    require(isinstance(doc, dict) and doc.get("project") == project and doc.get("input_branch") == "main"
            and not doc.keys() - {"project", "input_branch", "modules", "reserved_codes"},
            "编码登记的项目、输入分支或字段不匹配")
    modules, reserved = doc.get("modules", {}), doc.get("reserved_codes", [])
    require(isinstance(modules, dict) and isinstance(reserved, list), "登记需要 modules 对象和 reserved_codes 数组")
    taken = {valid_code(c, "退役编码") for c in reserved}
    require(len(taken) == len(reserved), "退役编码重复")
    result = {}
    for name, rec in modules.items():
        safe_name(name, "登记模块")
        require(isinstance(rec, dict) and set(rec) == {"module_code", "last_case_no"}, f"{name} 登记字段不完整")
        code, high = numbering(rec, name)
        # A registry records ownership and a high-water mark, not the active ID set.
        result[name] = Allocation(name, code, high, frozenset())
    validate_unique(result, taken)
    return result, taken


def validate_unique(modules, reserved=()):
    codes, ids, names, errors = {}, {}, {}, []
    for name, slot in modules.items():
        safe_name(name, "模块")
        alias = names.setdefault(key(name), name)
        if alias != name:
            errors.append(f"模块名规范化冲突 {alias} 与 {name}")
        if slot.code in reserved:
            errors.append(f"{name} 占用退役保留码 {slot.code}")
        owner = codes.setdefault(slot.code, name)
        if owner != name:
            errors.append(f"模块编码 {slot.code} 冲突 {owner} 与 {name}")
        for cid in sorted(slot.ids):
            prior = ids.setdefault(key(cid), slot)
            if prior.name != name:
                errors.append(f"用例 ID {cid} 冲突 {prior.name} 与 {name}")
    require(not errors, "\n".join(errors))
    return codes


def compare_history(old, current, renames=None, *, registry=False):
    """Disappearing codes remain occupied. A rename must be explicitly confirmed."""
    renames = renames or {}
    now = validate_unique(current)
    validate_unique(old)
    for name, prior in old.items():
        dest = renames.get(name, name)
        item = current.get(dest)
        owner = now.get(prior.code)
        require(not owner or owner == dest, f"历史编码 {prior.code} 被复用 {name} 与 {owner}")
        if not item:
            continue
        require(item.code == prior.code, f"{name} 模块编码变化 {prior.code} → {item.code}")
        require(item.high >= prior.high, f"{name} last_case_no 从 {prior.high} 回退到 {item.high}")
        if not registry:
            for cid in sorted(item.ids - prior.ids):
                require(serial(cid, item.code, dest) > prior.high, f"{dest} 复用已删除或保留的编号 {cid}")


def check_parallel(base, main, candidate, renames):
    """The two descendants can each pass their local checks yet allocate the same numbers."""
    compare_history(base, main, renames)
    compare_history(base, candidate, renames)
    prior = {item.code: item for item in base.values()}
    upstream = {item.code: item for item in main.values()}
    for item in candidate.values():
        ancestor, latest = prior.get(item.code), upstream.get(item.code)
        if item.name in main:
            require(main[item.name].code == item.code, f"{item.name} 两份快照的模块编码不一致")
        if not latest:
            require(not ancestor, f"{item.code} 主线已移除模块 {item.name}，须核对退役占用")
            continue
        require(ancestor is not None and latest.name == item.name,
                f"并行占用模块编码 {item.code}，主线 {latest.name} 与候选 {item.name}")
        both = sorted((latest.ids & item.ids) - ancestor.ids)
        require(not both, f"{item.name} 主线和候选并行新增撞号 {both}")
        require(not (latest.high > ancestor.high and item.high > ancestor.high),
                f"{item.name} 主线与候选同时推进流水号，可能复用已删除编号，请基于最新主线重新分配")


def options(modules, project, name, *, code=None, registry=None, histories=()):
    """Choose an unused code for a new module."""
    recorded, reserved = registry_state(registry, project)
    owners = validate_unique(modules, reserved)
    names = {key(k): k for k in modules}
    require(key(name) not in names, f"目标模块 {name} 与现有目录 {names.get(key(name))} 冲突")
    for origin in (recorded, *histories):
        validate_unique(origin)
        for old in origin.values():
            owners.setdefault(old.code, old.name)
    chosen = valid_code(code, name) if code is not None else suggest(name, set(owners) | reserved)
    require(chosen not in reserved, f"{name} 不得使用退役保留码 {chosen}")
    require(chosen not in owners, f"模块编码 {chosen} 冲突 {owners.get(chosen)} 与 {name}")
    return chosen


def check(project, *, root=None, registry=None, history=(), base=None, main=None, rename=()):
    project = Path(project).absolute()
    current = snapshot(project, root)
    require(current, f"{project} 未找到 V4 模块")
    recorded, reserved = registry_state(registry, project.name)
    validate_unique(current, reserved)
    renames = {}
    for pair in rename:
        name, dest = pair.split("=", 1)
        require(name not in renames and dest in current and name not in current and dest not in renames.values(),
                f"改名记录冲突或目标不存在 {pair}")
        renames[name] = dest
    compare_history(recorded, current, renames, registry=True)

    def previous(folder):
        require(Path(folder).absolute().name == project.name, "历史或并行快照必须属于同一项目")
        return snapshot(folder)

    for folder in history:
        compare_history(previous(folder), current, renames)
    require(bool(base) == bool(main), "并行检查需要同时指定 --base 和 --main")
    if base:
        check_parallel(previous(base), previous(main), current, renames)
    warnings = []
    if not history and not registry and not base:
        warnings.append("仅检查当前项目，未提供历史快照或编码登记，无法排除已退役编码或更早的占号")
    if registry and not history and not base:
        warnings.append("登记只证明编码归属和流水高位，检查已删除的具体编号需要历史快照")
    return dict(project=project.name, input_branch="main", warnings=warnings, parallel=bool(base),
                modules=[dict(module=m.name, module_code=m.code, last_case_no=m.high, count=len(m.ids))
                         for m in current.values()])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scan", action="store_true", help="按项目、模块和平台扫描内容根目录")
    parser.add_argument("--project", help="待验项目目录，扫描时为可选项目名")
    parser.add_argument("--module", help="扫描时按模块名筛选")
    parser.add_argument("--platform", choices=sorted(PLATFORM_TAGS))
    for name in ("root", "registry", "base", "main"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--history", action="append", type=Path, default=[])
    parser.add_argument("--rename", action="append", default=[], help="原模块名=新模块名")
    args = parser.parse_args()
    try:
        if args.scan:
            if not args.root or any((args.registry, args.base, args.main, args.history, args.rename)):
                parser.error("--scan 需要 --root，不能混用历史、登记、并行及改名校验")
            result = discover(args.root, args.project, args.module, args.platform)
        else:
            if not args.project or args.module or args.platform:
                parser.error("项目校验需要 --project，筛选模块或平台请使用 --scan")
            result = dict(ok=True, **check(args.project, root=args.root, registry=args.registry,
                                        history=args.history, base=args.base, main=args.main, rename=args.rename))
    except (ValueError, OSError, TypeError) as exc:
        result = dict(ok=False, error=str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
