#!/usr/bin/env python3
"""Compare V3 or V4 snapshots by ID before replacing any files. Never write to the inputs."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
from case_v4 import FIELDS
from case_consistency import check_design
from test_case_contract import read_input, CASE_FIELDS, require, validate_summary


def legacy_snapshot(data):
    require(data.version == "3.0", "增量检查支持 V3 和 V4，请单独处理其他历史格式")
    return data.metadata, {c["case_id"]: c for c in data.cases}, data.warnings


def identity(case):
    # Ignore IDs and presentation-only edits when detecting possible renumbering.
    return tuple(case[key] for key in ("precondition", "steps", "expected"))


def check_trace(summary, cases, deleted):
    validate_summary(summary, list(cases.values()))
    text = summary.read_text(encoding="utf-8")
    section = text.split("## 需求追溯覆盖", 1)[1].split("\n## ", 1)[0]
    by_id = defaultdict(list)
    errors = []
    for line in section.splitlines():
        cells = re.split(r"(?<!\\)\|", line.strip().strip("|"))
        if len(cells) != 5:
            continue
        permitted = [set(), set(), set()]
        ids = re.findall(r"(?<![A-Za-z0-9_-])TC-FP\d{3,}-\d{3,}(?![A-Za-z0-9_-])", cells[3])
        for cid in ids:
            if cid not in cases:
                errors.append(("仍引用已删除用例 " if cid in deleted else "未知用例 ") + cid)
            else:
                by_id[cid].append(cells)
                case = cases[cid]
                permitted[0].update(case["requirement_ids"])
                permitted[1].update(case["acceptance_criteria_ids"])
                permitted[2].add(case["functional_point_id"])
        # A summary may group several cases in one row or list an uncovered requirement.
        if ids:
            for i, prefix in enumerate(("REQ", "AC", "FP")):
                for key in re.findall(rf"(?<![A-Za-z0-9_-]){prefix}-\d{{3,}}(?![A-Za-z0-9_.-])", cells[i]):
                    if key not in permitted[i]:
                        errors.append(f"{', '.join(ids)} 追溯表多出 {key}")
    for cid, case in cases.items():
        rows = by_id[cid]
        for i, keys in enumerate((case["requirement_ids"], case["acceptance_criteria_ids"],
                                  [case["functional_point_id"]])):
            for key in keys:
                token = r"(?<![A-Za-z0-9_.-])" + re.escape(key) + r"(?![A-Za-z0-9_.-])"
                if not any(re.search(token, row[i]) for row in rows):
                    errors.append(f"{cid} 追溯表缺少 {key}")
    return errors


def v4_identity(row):
    return json.dumps([row.get(k) for k in ("precondition", "steps", "cleanup")],
                      ensure_ascii=False, sort_keys=True)


def compare_v4(left, right, allow_id, allow_field, history, summary):
    from case_v4 import read_v4
    from case_numbers import serial
    from generate_cases import historical_ids, next_id
    from v4_summary import check_summary, retired, section

    require(left.version == right.version == "4.0", "跨协议对比请使用迁移工具")
    require(not left.single and not right.single, "增量检查需要完整模块")
    require(left.module_code == right.module_code, "模块编码变化，旧 V4 换号需使用专用工具")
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
    if right.module_code:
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
        previous = set()
    else:
        previous = historical_ids(history)
    if left.linked.get("summary"):
        previous.update(retired(left.linked["summary"].read_text(encoding="utf-8")))
    for cid in added:
        if right.module_code:
            if serial(cid, right.module_code, right.path) <= floor:
                errors.append(f"疑似复用历史编号 {cid}")
            continue
        fp = new[cid].get("functional_point_id")
        if fp is None:
            if cid in previous:
                errors.append(f"疑似复用历史编号 {cid}")
            continue
        limit = next_id(fp, old.keys() | previous)
        prefix, high = limit.rsplit("-", 1)
        numeric = re.fullmatch(re.escape(prefix) + r"-(\d+)", cid)
        if cid in previous or (numeric and int(numeric[1]) < int(high)):
            errors.append(f"疑似复用历史编号或未追加 ID {cid}")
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


def compare(before, after, *, allow_id=(), allow_field=(), history=(), summary=None,
            before_root=None, after_root=None):
    left, right = read_input(before, before_root), read_input(after, after_root)
    if "4.0" in (left.version, right.version):
        return compare_v4(left, right, allow_id, allow_field, history, summary)
    meta, old, warnings = legacy_snapshot(left)
    new_meta, new, notes = legacy_snapshot(right)
    errors = []
    for key in ("program", "module", "platform", "generated_at"):
        if meta[key] != new_meta[key]:
            errors.append("模块身份或创建时间变化 metadata." + key)
    added, deleted = sorted(new.keys() - old.keys()), sorted(old.keys() - new.keys())
    fields = {cid: sorted(k for k in set(old[cid]) | set(new[cid])
                          if old[cid].get(k) != new[cid].get(k))
              for cid in sorted(old.keys() & new.keys()) if old[cid] != new[cid]}
    changed = set(added + deleted) | fields.keys()
    if allow_id:
        errors.extend(f"超出范围 {cid}" for cid in sorted(changed - set(allow_id)))
    if allow_field:
        errors.extend(f"{cid} 字段超出范围 {name}" for cid, names in fields.items()
                      for name in sorted(set(names) - set(allow_field)))
        if added or deleted:
            errors.append("仅允许修改字段，实际发生了新增或删除")
    previous = defaultdict(set)
    for path in history:
        version, data, _ = legacy_snapshot(read_input(path))
        require(all(meta[key] == version[key] for key in ("program", "module", "platform")),
                "历史文件模块身份不匹配")
        for cid in data:
            previous[cid].add(str(path))
    high = defaultdict(int)
    for cid in old.keys() | previous.keys():
        fp, number = cid.rsplit("-", 1)
        high[fp] = max(high[fp], int(number))
    for cid in added:
        fp, number = cid.rsplit("-", 1)
        if cid in previous or int(number) <= high[fp]:
            errors.append("疑似复用历史编号或未追加 ID " + cid)
    originals = defaultdict(set)
    for cid in deleted + list(fields):
        originals[identity(old[cid])].add(cid)
    for cid in added + list(fields):
        if cid in old and identity(new[cid]) == identity(old[cid]):
            continue
        matches = originals[identity(new[cid])] - {cid}
        if matches:
            errors.append(f"疑似重新编号 {', '.join(sorted(matches))} → {cid}")
    if summary:
        errors.extend(check_trace(summary, new, deleted))
    elif new_meta["artifacts"]["summary"]:
        warnings.append("未提供 --summary，关联总结统计和追溯尚未检查")
    if not history:
        warnings.append("仅按原文件核对编号，已从更早版本删除的编号需另提供 --history")
    problems, design_notes = check_design(new.values(), old)
    errors.extend(problems)
    warnings.extend(design_notes)
    return dict(before=len(old), after=len(new), added=added, deleted=deleted, modified=fields,
                unchanged=len(new)-len(added)-len(fields), priorities=dict(Counter(c["priority"] for c in new.values())),
                metadata=sorted(k for k in meta.keys() | new_meta.keys() if meta.get(k) != new_meta.get(k)),
                summary_checked=bool(summary), warnings=warnings + notes, errors=errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--allow-id", action="append", default=[])
    parser.add_argument("--allow-field", choices=sorted(FIELDS | CASE_FIELDS | {"directory"}), action="append", default=[])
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
        print(json.dumps({"errors":[str(exc)]}, ensure_ascii=False) if structured else f"校验失败，{exc}")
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
