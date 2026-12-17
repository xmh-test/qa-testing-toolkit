#!/usr/bin/env python3
"""Compare V3 snapshots by ID before replacing any files. Never write to the inputs."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
from test_case_contract import CASE_FIELDS, no_duplicate_keys, require, validate, validate_summary


def read(path):
    doc = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicate_keys)
    cases, version, warnings = validate(doc)
    require(version == "3.0", "增量检查仅面向 V3，请单独处理历史格式升级")
    return doc["metadata"], {c["case_id"]: c for c in cases}, warnings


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


def compare(before, after, *, allow_id=(), allow_field=(), history=(), summary=None):
    meta, old, warnings = read(before)
    new_meta, new, notes = read(after)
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
        version, data, _ = read(path)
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
    return dict(before=len(old), after=len(new), added=added, deleted=deleted, modified=fields,
                unchanged=len(new)-len(added)-len(fields), priorities=dict(Counter(c["priority"] for c in new.values())),
                metadata=sorted(k for k in meta.keys() | new_meta.keys() if meta.get(k) != new_meta.get(k)),
                summary_checked=bool(summary), warnings=warnings + notes, errors=errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--allow-id", action="append", default=[])
    parser.add_argument("--allow-field", choices=sorted(CASE_FIELDS | {"directory"}), action="append", default=[])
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
        print("metadata 变化", result["metadata"], "优先级", result["priorities"])
        for msg in result["warnings"] + result["errors"]:
            print(msg)
    return int(bool(result["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
