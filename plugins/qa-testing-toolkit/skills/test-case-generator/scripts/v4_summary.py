"""Regenerate only the owned sections of a module's single Markdown summary."""
from collections import Counter, defaultdict
import json
from pathlib import Path

from case_v4 import sorted_rows
from test_case_contract import PRIORITIES, require

BEGIN = "<!-- qa-v4:begin -->"
END = "<!-- qa-v4:end -->"
RETIRED = "保留已删除编号 "


def section(text):
    require(text.count(BEGIN) == text.count(END) <= 1, "总结自动统计标记不完整或重复")
    if BEGIN not in text:
        return ""
    require(text.index(BEGIN) < text.index(END), "总结自动统计标记顺序错误")
    return text[text.index(BEGIN):text.index(END) + len(END)]


def retired(text):
    for line in section(text).splitlines():
        if line.startswith(RETIRED):
            ids = json.loads(line[len(RETIRED):])
            require(isinstance(ids, list) and all(isinstance(i, str) for i in ids), "保留编号损坏")
            return set(ids)
    return set()


def cell(value):
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>")


def render(module, cases, points, previous="", reserved=()):
    rows = sorted_rows(cases)
    priorities = Counter(c["priority"] for c in rows)
    platforms = Counter(p for c in rows for p in c["platforms"])
    groups = defaultdict(list)
    for case in rows:
        groups[case["functional_point_id"]].append(case)
    refs = {k: {v for c in rows for v in c.get(k, [])}
            for k in ("requirement_ids", "acceptance_criteria_ids")}
    lines = [BEGIN, "## 模块统计", "",
             f"用例总数 {len(rows)} · 功能点 {len(groups)} · 需求 {len(refs['requirement_ids'])} · 验收标准 {len(refs['acceptance_criteria_ids'])}",
             "", " · ".join(f"{p} {priorities[p]}" for p in PRIORITIES),
             "", "适用端（多端分别计数） " + " · ".join(f"{p} {platforms[p]}" for p in sorted(platforms)),
             "", "## 功能点", "", "| 编号 | 用户目标 | 用例数 |", "| --- | --- | ---: |"]
    for fp, items in groups.items():
        name = points[fp].partition("_")[2] or "待确认"
        lines.append(f"| {cell(fp)} | {cell(name)} | {len(items)} |")
    lines.extend(["", "## 需求追溯", "", "| 功能点 | 用例 ID | 需求编号 | 验收标准编号 |", "| --- | --- | --- | --- |"])
    for row in rows:
        values = [row["functional_point_id"], row["case_id"]]
        values.extend("、".join(row.get(k, [])) or "—" for k in refs)
        lines.append("| " + " | ".join(map(cell, values)) + " |")
    if reserved:
        lines.extend(["", RETIRED + json.dumps(sorted(reserved), ensure_ascii=False)])
    lines.append(END)
    generated = "\n".join(lines)
    existing = section(previous)
    if existing:
        return previous.replace(existing, generated)
    header = previous or f"# {module}测试用例总结"
    return header.rstrip() + "\n\n" + generated + "\n"


def check_summary(data, path):
    path = Path(path).absolute()
    require(not data.single and data.linked.get("summary") == path,
            f"{path} 请使用整个模块及入口关联的总结")
    old = path.read_bytes().decode("utf-8")
    require(section(old), f"{path} 自定义总结请人工核对")
    reserved = retired(old)
    require(not reserved.intersection(data.paths), f"{path} 已删除编号被复用")
    require(render(data.path.parent.name, data.cases, data.points, old, reserved) == old,
            f"{path} 模块统计或追溯未同步")
