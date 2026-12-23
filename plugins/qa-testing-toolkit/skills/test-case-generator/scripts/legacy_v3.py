"""Non-destructive V3 preview. Ambiguous rows are evidence, never write candidates."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

from case_v4 import FIELDS, FP, POINT_NAMES, is_v3, json_file, key, nonempty, safe_name, validate_case
from test_case_contract import PLATFORM_TAGS, PRIORITIES, require, validate

NUMBER = re.compile(r"^\s*(\d+)(?:[.．](?!\d)|[、)）:：])\s*(.*)$")
KNOWN = FIELDS | {"functional_module", "directory", "expected"}
META = {"program", "module", "platform", "source", "artifacts", "generated_at", "updated_at", "change_source"}


def units(value, *, paragraph=False):
    """Keep explicit numbers until both sides have been checked. Arrays define item boundaries."""
    chunks = value if isinstance(value, list) else [value]
    require(chunks and all(map(nonempty, chunks)), "需要非空文本或文本数组")
    items = []
    for chunk in chunks:
        lines = chunk.splitlines()
        if not any(NUMBER.match(line) for line in lines):
            if isinstance(value, list) or paragraph:
                items.append((None, chunk))
            else:
                items.extend((None, line) for line in lines if line.strip())
            continue
        for line in lines:
            m = NUMBER.match(line)
            if m:
                items.append((int(m[1]), m[2]))
            elif line.strip() or items:
                require(items and items[-1][0] is not None, "混合编号与无编号文本")
                n, prev = items[-1]
                items[-1] = (n, prev + "\n" + line)
    require(all(nonempty(s) for _, s in items), "编号项缺少内容")
    require(len({n is None for n, _ in items}) == 1, "编号不完整")
    return items


def pair(steps, expected):
    actions = units(steps)
    outcomes = units(expected, paragraph=len(actions) == 1)
    def indexed(items, field):
        result = {}
        for pos, (number, value) in enumerate(items, 1):
            idx = pos if number is None else number
            require(idx > 0 and idx not in result, f"{field} 序号 {idx} 重复或无效")
            result[idx] = value
        return result
    a, b = indexed(actions, "steps"), indexed(outcomes, "expected")
    require(list(a) == list(range(1, len(a)+1)), f"操作编号不连续或乱序 {list(a)}")
    require(a.keys() == b.keys(), f"缺少预期 {sorted(a.keys()-b.keys())}，无对应动作 {sorted(b.keys()-a.keys())}")
    return [{"action": action, "expected": b[i]} for i, action in a.items()]


def blocks(value):
    if value in (None, "", []):
        return []
    items = units(value, paragraph=True)
    if items[0][0] is not None:
        require([n for n, _ in items] == list(range(1, len(items)+1)), "编号不连续")
    return [s for _, s in items]


def preview(path, *, allow_unclassified=False):
    path = Path(path)
    doc = json_file(path)
    require(is_v3(doc) and isinstance(doc.get("metadata"), dict), f"{path} 仅支持 V3 汇总文件")
    meta = doc["metadata"]
    errors, extensions, warnings, rows = [], [], [], []
    try:
        validate(doc)
    except (ValueError, TypeError, KeyError) as exc:
        warnings.append(f"{path} 不符合 V3 严格生成规范，按兼容方式预检：{exc}")

    def extra(obj, fields, pos):
        for k in sorted(obj.keys() - fields):
            extensions.append({"file": str(path), "location": f"{pos}.{k}", "value": obj[k]})

    extra(doc, {"schema_version", "metadata", "cases"}, "$")
    extra(meta, META, "metadata")
    if isinstance(meta.get("artifacts"), dict):
        extra(meta["artifacts"], {"summary"}, "metadata.artifacts")
    occurrences = {}
    for i, src in enumerate(doc["cases"]):
        cid = src.get("case_id") if isinstance(src, dict) else None
        if nonempty(cid):
            occurrences.setdefault(key(cid), []).append(i)
    for i, src in enumerate(doc["cases"]):
        start = len(errors)
        cid = src.get("case_id") if isinstance(src, dict) else None
        def error(field, reason, value):
            errors.append(dict(file=str(path), index=i, case_id=cid,
                               location=f"cases[{i}].{field}", field=field,
                               reason=str(reason), value=value))
        if not isinstance(src, dict):
            error("case", "用例须为对象", src)
            continue
        extra(src, KNOWN, f"cases[{i}]")
        try:
            safe_name(cid, "case_id")
            ids = occurrences[key(cid)]
            if len(ids) > 1:
                error("case_id", f"重号或大小写冲突，原位置 {ids}", cid)
        except ValueError as exc:
            error("case_id", exc, cid)
        fp = src.get("functional_point_id")
        if allow_unclassified and "functional_point_id" not in src:
            if POINT_NAMES & src.keys():
                error("functional_point_id", "已有功能点名称，需核对编号", fp)
        elif not isinstance(fp, str) or not FP.fullmatch(fp):
            error("functional_point_id", "缺失或格式不明，禁止从用例 ID 猜测", fp)
        row = {k:src[k] for k in sorted(FIELDS) if k in src}
        for field in ("title", "case_type"):
            if not nonempty(src.get(field)):
                error(field, "缺少文本", src.get(field))
        if src.get("priority") not in PRIORITIES:
            error("priority", "优先级未设置或无效，保留原值待核对", src.get("priority"))
        for field in ("requirement_ids", "acceptance_criteria_ids"):
            if field in src and (not isinstance(src[field], list) or not all(map(nonempty,src[field]))):
                error(field,"追溯信息不是文本数组",src[field])
        for field in ("precondition", "cleanup"):
            if field == "cleanup" and field not in src:
                continue
            try:
                row[field] = blocks(src.get(field))
            except ValueError as exc:
                error(field, exc, src.get(field))
        try:
            row["steps"] = pair(src.get("steps"), src.get("expected"))
        except ValueError as exc:
            error("steps/expected", exc, {k:src.get(k) for k in ("steps","expected")})

        tags = src.get("tags")
        valid = isinstance(tags,list) and all(map(nonempty,tags))
        labels = list(dict.fromkeys(tags)) if valid else []
        platforms = [s for s in labels if s in PLATFORM_TAGS]
        business = [s for s in labels if s not in PLATFORM_TAGS and s != "destructive"]
        if not platforms:
            error("platforms", "旧标签没有可确认的适用端", tags)
        if "platforms" in src and (not isinstance(src["platforms"], list)
                or not all(map(nonempty,src["platforms"])) or set(src["platforms"]) != set(platforms)):
            error("platforms", "平台字段与旧标签矛盾", src["platforms"])
        row["platforms"] = platforms
        if business:
            row["tags"] = business
        else:
            row.pop("tags", None)
        if "destructive" in src:
            if type(src["destructive"]) is not bool or ("destructive" in labels and not src["destructive"]):
                error("destructive", "破坏性字段无效或与旧标签矛盾", src["destructive"])
        elif "destructive" in labels:
            row["destructive"] = True
        elif valid and platforms:
            # A V3 platform-tag list encodes a destructive action by presence of that marker.
            row["destructive"] = False
        else:
            error("destructive", "缺少可信的 V3 标签，风险待核对", tags)
        if "backend_required" in src and type(src["backend_required"]) is not bool:
            error("backend_required", "后端测试标记必须为布尔值或省略",src["backend_required"])
        if len(errors) == start:
            try:
                validate_case(row, f"{path} cases[{i}]", new=True)
                rows.append(row)
            except ValueError as exc:
                error("case", exc, src)
    if not doc["cases"]:
        errors.append(dict(file=str(path),field="cases",reason="空模块",value=[]))
    return dict(version="3.0", raw=doc, cases=rows, total=len(doc["cases"]), valid=len(rows),
                invalid=len(doc["cases"])-len(rows), warnings=warnings, errors=errors,
                extensions=extensions, priorities=dict(Counter(c["priority"] for c in rows)))
