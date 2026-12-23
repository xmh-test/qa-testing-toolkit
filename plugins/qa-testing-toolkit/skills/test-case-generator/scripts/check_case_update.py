#!/usr/bin/env python3
"""Compare numbered V4 snapshots by ID before replacing any files. Never write to the inputs."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from case_consistency import check_design
from case_numbers import serial
from case_v4 import FIELDS, read_v4, require
from v4_summary import check_summary, section


def v4_identity(row):
    return json.dumps([row.get(k) for k in ("precondition", "steps", "cleanup")],
                      ensure_ascii=False, sort_keys=True)


def compare(before, after, *, allow_id=(), allow_field=(), history=(), summary=None,
            before_root=None, after_root=None):
    left, right = read_v4(before, before_root), read_v4(after, after_root)
    require(not left.single and not right.single, "增量检查需要完整模块")
    require(left.module_code == right.module_code, "模块编码变化，请核对前后快照")
    old = {c["case_id"]: c for c in left.cases}
    new = {c["case_id"]: c for c in right.cases}
    added, deleted = sorted(new.keys() - old.keys()), sorted(old.keys() - new.keys())
    shared = sorted(old.keys() & new.keys())
    fields = {cid: sorted(k for k in old[cid].keys() | new[cid].keys()
                          if k not in old[cid] or k not in new[cid] or old[cid][k] != new[cid][k])
              for cid in shared if old[cid] != new[cid]}
    moved = {cid: [left.paths[cid], right.paths[cid]] for cid in shared
             if left.paths[cid] != right.paths[cid]}
    errors = []
    if allow_id:
        touched = set(added + deleted) | fields.keys() | moved.keys()
        errors.extend(f"超出范围 {cid}" for cid in sorted(touched - set(allow_id)))
    if allow_field:
        errors.extend(f"{cid} 字段超出范围 {name}" for cid, names in fields.items()
                      for name in sorted(set(names) - set(allow_field)))
        if added or deleted or moved:
            errors.append("仅允许修改字段，实际发生了新增、移动或删除")
    floor = left.last_case_no
    for p in history:
        earlier = read_v4(p)
        require(not earlier.single and earlier.module_code == right.module_code
                and earlier.path.parent.parent.name == right.path.parent.parent.name, "历史模块或项目不匹配")
        floor = max(floor, earlier.last_case_no)
    if right.last_case_no < floor:
        errors.append(f"last_case_no 回退，历史高位为 {floor}")
    if allow_field and right.last_case_no != left.last_case_no:
        errors.append("仅允许修改字段，流水高位发生变化")
    for cid in added:
        if serial(cid, right.module_code, right.path) <= floor:
            errors.append(f"疑似复用历史编号 {cid}")
    originals = defaultdict(set)
    for cid in deleted + list(fields):
        originals[v4_identity(old[cid])].add(cid)
    for cid in added + list(fields):
        if cid in old and v4_identity(old[cid]) == v4_identity(new[cid]):
            continue
        matches = originals[v4_identity(new[cid])] - {cid}
        if matches:
            errors.append(f"疑似重新编号 {', '.join(sorted(matches))} → {cid}")
    problems, notes = check_design(new.values(), old)
    errors.extend(problems)
    warnings = left.warnings + right.warnings + notes
    path = summary or right.linked.get("summary")
    checked = False
    if path and (summary or section(path.read_text(encoding="utf-8"))):
        check_summary(right, path)
        checked = True
    elif path:
        warnings.append(f"自定义总结请人工核对 {path}")
    meta = sorted(k for k in left.metadata.keys() | right.metadata.keys()
                  if left.metadata.get(k) != right.metadata.get(k))
    if allow_field and meta:
        errors.append("仅允许修改用例字段，模块引用发生改变")
    return dict(before=len(old), after=len(new), added=added, deleted=deleted, modified=fields,
                moved=moved, unchanged=len(shared)-len(fields), module_code=right.module_code,
                last_case_no=right.last_case_no,
                priorities=dict(Counter(c["priority"] for c in new.values())), metadata=meta,
                summary_checked=checked, warnings=warnings, errors=errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--allow-id", action="append", default=[])
    parser.add_argument("--allow-field", choices=sorted(FIELDS), action="append", default=[])
    parser.add_argument("--before-root", type=Path, help="原始快照的内容根目录")
    parser.add_argument("--after-root", type=Path, help="候选快照的内容根目录")
    parser.add_argument("--history", action="append", type=Path, default=[])
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--json", action="store_true")
    args = vars(parser.parse_args())
    structured = args.pop("json")
    try:
        result = compare(**args)
    except (ValueError, OSError, TypeError) as exc:
        if structured:
            print(json.dumps({"errors": [str(exc)]}, ensure_ascii=False))
        else:
            print(f"校验失败，{exc}", file=sys.stderr)
        return 2
    if structured:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"原用例 {result['before']} 条，更新后 {result['after']} 条，未变化 {result['unchanged']} 条")
        for key, label in (("added", "新增"), ("deleted", "删除"), ("modified", "修改")):
            print(label, len(result[key]), json.dumps(result[key], ensure_ascii=False))
        if result.get("moved"):
            print("移动", result["moved"])
        print("metadata 变化", result["metadata"], "优先级", result["priorities"])
        for msg in result["warnings"] + result["errors"]:
            print(msg)
    return int(bool(result["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
