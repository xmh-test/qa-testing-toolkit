#!/usr/bin/env python3
"""Shared, read-only contract validation for test-case generation and export."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True

BASE_FIELDS = {
    "title", "tags", "priority", "case_type",
    "precondition", "steps", "expected", "functional_module",
}
TRACE_FIELDS = {
    "case_id", "requirement_ids", "acceptance_criteria_ids", "functional_point_id",
}
CASE_FIELDS = BASE_FIELDS | TRACE_FIELDS
LEGACY_FIELDS = {"design_methods", "bdd_scenario_id", "ddt_dataset_ids", "ddt_row_id"}
META_FIELDS = {"program", "module", "platform", "source", "generated_at", "artifacts"}
PLATFORM_TAGS = frozenset({"web", "mobile", "desktop", "api"})
PRIORITIES = ("P0", "P1", "P2", "P3")
CASE_TYPES = {"功能用例", "移动端用例", "兼容性用例", "性能用例", "安全用例", "接口用例"}
TITLE_RE = re.compile(r"^【([^【】\[\]/\n]+)】【([^【】\[\]/\n]+)】([^【】\n]+)，([^【】\n]+)$")


class ValidationError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValidationError(message)


def text(value, label: str) -> str:
    require(isinstance(value, str) and bool(value.strip()), f"{label} 必须是非空字符串")
    return value


def strings(value, label: str) -> list[str]:
    require(isinstance(value, list) and bool(value), f"{label} 必须是非空字符串数组")
    for item in value:
        text(item, label)
    require(len(value) == len(set(value)), f"{label} 不得重复")
    return value


def valid_platforms(value: object) -> bool:
    if not isinstance(value, str):
        return False
    parts = value.split("|")
    tags = set(parts)
    return len(tags) == len(parts) and tags <= PLATFORM_TAGS


def numbered(value, label: str) -> int:
    lines = text(value, label).splitlines()
    for number, line in enumerate(lines, 1):
        match = re.fullmatch(r"(\d+)\.\s+(\S.*)", line.strip())
        require(match is not None and int(match[1]) == number,
                f"{label} 必须从 1 连续编号且每行非空，第 {number} 行错误")
    return len(lines)


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"JSON 存在重复字段：{key}")
        result[key] = value
    return result


def validate(payload) -> tuple[list[dict], str, list[str]]:
    warnings = []
    if isinstance(payload, list):
        version, cases, metadata = "1.0", payload, None
    else:
        require(isinstance(payload, dict), "根节点必须为对象或 V1 数组")
        require(set(payload) == {"schema_version", "metadata", "cases"}, "根对象字段不符合协议")
        version = payload["schema_version"]
        require(version in ("2.0", "3.0"), "不支持的 schema_version")
        metadata, cases = payload["metadata"], payload["cases"]
        require(isinstance(metadata, dict) and META_FIELDS <= set(metadata), "metadata 缺少必填字段")
        for key in META_FIELDS - {"artifacts"}:
            text(metadata[key], f"metadata.{key}")
        artifacts = metadata["artifacts"]
        require(isinstance(artifacts, dict), "metadata.artifacts 必须是对象")
        if version == "3.0":
            require(set(metadata) <= META_FIELDS | {"updated_at", "change_source"}, "metadata 含未知字段")
            require(set(artifacts) == {"summary"}, "artifacts 仅允许 summary")
            for key in ("generated_at", "updated_at"):
                if key in metadata:
                    value = text(metadata[key], key)
                    require(re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", value) is not None,
                            f"{key} 时间格式错误")
                    try:
                        datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
                    except ValueError as exc:
                        raise ValidationError(f"{key} 日期无效") from exc
            if "change_source" in metadata:
                text(metadata["change_source"], "change_source")
            require(valid_platforms(metadata["platform"]), "metadata.platform 无效")
        else:
            require(set(metadata) <= META_FIELDS | {"generation_strategy", "updated_at", "change_source"},
                    "旧版 metadata 含未知字段，停止以避免丢失内容")
            require(metadata.get("generation_strategy") == "functional-point",
                    "仅支持旧版纯常规用例；混合资产请保留原文件并另行处理")
            require(set(artifacts) == {"summary", "bdd", "ddt"}
                    and artifacts["bdd"] is None and artifacts["ddt"] is None,
                    "旧版仍包含专项引用，不能自动转换")
        require(artifacts["summary"] is None or
                isinstance(artifacts["summary"], str) and bool(artifacts["summary"].strip()),
                "summary 必须是非空路径或 null")

    require(isinstance(cases, list) and bool(cases), "cases 必须是非空数组")
    ids, titles, seen_platforms = set(), set(), set()
    expected_fields = BASE_FIELDS | {"directory"} if version == "1.0" else CASE_FIELDS
    if version == "2.0":
        expected_fields = CASE_FIELDS | LEGACY_FIELDS | {"directory"}
    for index, case in enumerate(cases, 1):
        label = f"cases[{index}]"
        require(isinstance(case, dict), f"{label} 必须为对象")
        required = expected_fields
        allowed = required | {"directory"}
        require(required <= set(case) <= allowed,
                f"{label} 缺少字段 {sorted(required - set(case))}，未知字段 {sorted(set(case) - allowed)}")
        for key in BASE_FIELDS - {"tags"}:
            text(case[key], f"{label}.{key}")
        tags = strings(case["tags"], f"{label}.tags")
        platform_tags = set(tags) - {"destructive"}
        require(bool(platform_tags) and platform_tags <= PLATFORM_TAGS, f"{label} 平台 tag 无效")
        require("destructive" not in tags or tags[-1] == "destructive", f"{label} destructive 必须放末尾")
        seen_platforms.update(platform_tags)
        require(case["priority"] in PRIORITIES, f"{label} 优先级无效")
        if version != "3.0":
            parts = text(case["directory"], f"{label}.directory").split("|")
            require(len(parts) == 3 and all(p.strip() for p in parts), f"{label} directory 必须是非空三段")
            require(case["functional_module"] == parts[2], f"{label} 模块与目录不一致")
        if version == "3.0":
            if "directory" in case:
                require(isinstance(case["directory"], str), f"{label}.directory 历史字段必须为文本")
            require(case["functional_module"] == metadata["module"], f"{label} 功能模块与 metadata.module 不一致")
            require(set(case["case_type"].split("|")) <= CASE_TYPES, f"{label} case_type 无效")
            numbered(case["precondition"], f"{label}.precondition")
        require(numbered(case["steps"], f"{label}.steps") ==
                numbered(case["expected"], f"{label}.expected"), f"{label} 步骤与预期数量不一致")
        title = case["title"]
        match = TITLE_RE.fullmatch(title)
        title_ok = match is not None and all(part.strip() for part in match.groups())
        if version == "3.0":
            require(title_ok, f"{label} 标题必须为【功能分类】【场景摘要】核心操作，预期结果")
        elif not title_ok:
            warnings.append(f"{label} 旧版标题未采用新规范；原内容保持")
        if not 20 <= len(title) <= 60:
            warnings.append(f"{label} 标题长度建议 20～60 字，请人工判断可读性")
        if title in titles:
            warnings.append(f"{label} 标题重复，请检查是否为重复用例或缺少区分条件")
        titles.add(title)
        if version != "1.0":
            case_id = text(case["case_id"], f"{label}.case_id")
            fp = text(case["functional_point_id"], f"{label}.functional_point_id")
            require(re.fullmatch(r"FP-\d{3,}", fp) is not None, f"{label} FP 格式错误")
            require(re.fullmatch(re.escape(f"TC-{fp.replace('-', '')}-") + r"\d{3,}", case_id) is not None,
                    f"{label} ID 格式错误或与 FP 不对应")
            require(case_id not in ids, f"{label} case_id 重复")
            ids.add(case_id)
            strings(case["requirement_ids"], f"{label}.requirement_ids")
            strings(case["acceptance_criteria_ids"], f"{label}.acceptance_criteria_ids")
        if version == "2.0":
            require(case["design_methods"] == ["functional-point"] and case["bdd_scenario_id"] is None
                    and case["ddt_dataset_ids"] == [] and case["ddt_row_id"] is None,
                    f"{label} 不是纯常规用例，停止以避免丢失专项内容")
    if version == "3.0":
        require(seen_platforms <= set(metadata["platform"].split("|")), "用例平台超出 metadata.platform")
    if version != "3.0":
        warnings.insert(0, f"读取历史 V{version}；未修改输入，更新时请另存 V3")
    return cases, version, warnings


def read_input(path, root=None):
    """Shared CLI reader. Keep the V1–V3 contract for explicit legacy validation."""
    from case_v4 import CaseSet, is_v3, json_file, read_v4
    path = Path(path).absolute()
    if root:
        from check_case_links import content_path
        boundary = Path(root).resolve(strict=True)
        content_path(boundary, path.relative_to(boundary).as_posix())
    require(not path.is_symlink(), f"{path} 禁止符号链接")
    if path.is_dir():
        entry = path / "module.json"
        if not entry.exists():
            from case_v4 import legacy_entries
            found = list(legacy_entries(path))
            require(len(found) == 1, f"{path} 需要唯一 V3 用例文件或 V4 module.json，候选 {found}")
            path = found[0]
        else:
            path = entry
    if path.parent.parent.name == "cases" and (path.parent.parent.parent / "module.json").is_file():
        return read_v4(path, root)
    data = json_file(path)
    if not is_v3(data) and (path.name == "module.json" or isinstance(data, dict) and (
            "case_id" in data or data.get("schema_version") == "4.0")):
        return read_v4(path, root)
    if is_v3(data) and path.name != "module.json" and (path.parent / "module.json").exists():
        raise ValidationError(f"{path} 与 module.json 并存，请核对入口")
    cases, version, warnings = validate(data)
    return CaseSet(version, path, cases, data.get("metadata", {}) if isinstance(data, dict) else {}, warnings=warnings)


def load_document(path: Path) -> tuple[list[dict], str, list[str]]:
    data = read_input(path)
    return data.cases, data.version, data.warnings


def validate_summary(path: Path, cases: list[dict]) -> None:
    """Check the default summary structure and final counts, not semantic coverage."""
    summary = path.read_text(encoding="utf-8")
    template = (Path(__file__).resolve().parents[1] / "references/test_case_template.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## .+$", template, re.MULTILINE)
    require(re.findall(r"^## .+$", summary, re.MULTILINE) == headings, "总结二级章节与默认模板不一致")
    for heading in headings:
        section = summary.split(heading, 1)[1].split("\n## ", 1)[0]
        model_section = template.split(heading, 1)[1].split("\n## ", 1)[0]
        header = next((line for line in model_section.splitlines() if line.startswith("|")), None)
        if header:
            cells = lambda row: [cell.strip() for cell in row.strip().strip("|").split("|")]
            actual = next((line for line in section.splitlines() if line.startswith("|")), "")
            require(cells(actual) == cells(header), f"{heading} 表头与默认模板不一致")
    metrics = {}
    for line in summary.splitlines():
        if line.startswith("|"):
            parts = [part.strip() for part in line.strip().strip("|").split("|")]
            if len(parts) == 2 and not all(re.fullmatch(r":?-+:?", part) for part in parts):
                require(parts[0] not in metrics or parts[0] == "指标", f"总结指标重复：{parts[0]}")
                metrics[parts[0]] = parts[1]
    for key in ("用例总数", "最终用例数"):
        require(metrics.get(key) == str(len(cases)), f"总结 {key} 与 JSON 不一致")
    counts = Counter(case["priority"] for case in cases)
    priority_key = " / ".join(PRIORITIES)
    summary_priorities = PRIORITIES
    # Read historical three-level summaries only when no P3 case is present.
    if priority_key not in metrics and "P0 / P1 / P2" in metrics and counts["P3"] == 0:
        priority_key = "P0 / P1 / P2"
        summary_priorities = PRIORITIES[:3]
    require(metrics.get(priority_key, "").replace(" ", "") ==
            "/".join(str(counts[p]) for p in summary_priorities), "总结优先级数量与 JSON 不一致")
    require(not ("P0 / P1 / P2" in metrics and " / ".join(PRIORITIES) in metrics),
            "总结不得同时包含三等级与四等级优先级统计")


def display_case(row):
    print(f"\n{row['case_id']}  {row['title']}")
    for name, label in (("precondition", "前置条件"), ("steps", "操作与预期"), ("cleanup", "清理操作")):
        if row.get(name):
            print(label)
            for i, item in enumerate(row[name], 1):
                if name == "steps":
                    print(f"  {i}. {item['action']}\n     预期 {item['expected']}")
                else:
                    print(f"  {i}. {item}")


def main() -> int:
    parser = argparse.ArgumentParser(description="检查用例数据协议、分端重复和预期分支，业务语义另行评审")
    parser.add_argument("cases", type=Path)
    parser.add_argument("--root", type=Path, help="解析材料路径的仓库根目录")
    parser.add_argument("--summary", type=Path, help="核对完整模块总结")
    parser.add_argument("--json", action="store_true", help="输出结构化校验结果")
    parser.add_argument("--compat", action="store_true", help="只读预览宽松 V3，保留原文和待核对项")
    parser.add_argument("--details", action="store_true", help="展示 V4 步骤和独立的清理操作")
    args = parser.parse_args()
    if args.details and (args.json or args.compat):
        parser.error("--details 与 --json、--compat 分开使用")
    try:
        if args.compat:
            from legacy_v3 import preview
            result = preview(args.cases)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return int(bool(result["errors"]))
        data = read_input(args.cases, args.root)
        cases, version, warnings = data.cases, data.version, data.warnings
        require(not args.details or version == "4.0", "--details 需要 V4 输入")
        if args.summary:
            if version == "4.0":
                from v4_summary import check_summary
                check_summary(data, args.summary)
            else:
                validate_summary(args.summary, cases)
    except (OSError, ValueError) as exc:
        print(f"校验失败：{exc}", file=sys.stderr)
        return 1
    # Design checks belong to authoring and review, not the shared storage
    # boundary used by migration, spreadsheet export and feedback readers.
    errors = []
    if version in ("3.0", "4.0"):
        from case_consistency import check_design
        errors, notes = check_design(cases)
        warnings.extend(notes)
    if args.json:
        report = data.report()
        if errors:
            report["errors"] = errors
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return int(bool(errors))
    print(f"结构校验通过：V{version}，{len(cases)} 条，优先级 {dict(Counter(c['priority'] for c in cases))}")
    for warning in warnings:
        print(f"警告：{warning}")
    for message in errors:
        print(f"用例设计校验失败：{message}", file=sys.stderr)
    if args.details:
        for row in cases:
            display_case(row)
    if version == "4.0" and data.single:
        print("仅校验单条内容与路径，未核对模块重复 ID 或关联材料。")
    if args.summary:
        print("默认总结模板与最终数量检查通过。")
    print("业务覆盖、规则来源、分类粒度与总结一致性仍需语义评审。")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
