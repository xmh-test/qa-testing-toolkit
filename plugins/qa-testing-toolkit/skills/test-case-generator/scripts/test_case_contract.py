#!/usr/bin/env python3
"""Review one V4 case or a complete numbered module."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from case_v4 import EXECUTION_METHODS, method_label, method_steps, read_v4
from case_consistency import check_design
from v4_summary import check_summary


def display_case(row):
    print(f"\n{row['case_id']}  {row['title']}")
    print("后端测试", {True: "是", False: "否", None: "未设置"}[row.get("backend_required")])
    for method, indices in method_steps(row).items():
        print(f"  {EXECUTION_METHODS[method]} · 步骤 {'、'.join(map(str, indices))}")
    for name, label in (("precondition", "前置条件"), ("steps", "操作与预期"), ("cleanup", "清理操作")):
        if row.get(name):
            print(label)
            for i, item in enumerate(row[name], 1):
                if name == "steps":
                    print(f"  {i}. {item['action']}\n     预期 {item['expected']}")
                    print(f"     推荐执行方式 {method_label(item)}")
                else:
                    print(f"  {i}. {item}")


def main() -> int:
    parser = argparse.ArgumentParser(description="检查用例数据协议、分端重复和预期分支，业务语义另行评审")
    parser.add_argument("cases", type=Path)
    parser.add_argument("--root", type=Path, help="解析材料路径的仓库根目录")
    parser.add_argument("--summary", type=Path, help="核对完整模块总结")
    parser.add_argument("--json", action="store_true", help="输出结构化校验结果")
    parser.add_argument("--links", action="store_true", help="列出模块关联的需求和总结文件")
    parser.add_argument("--details", action="store_true", help="展示 V4 步骤、推荐执行方式和独立的清理操作")
    args = parser.parse_args()
    if args.details and args.json:
        parser.error("--details 与 --json 分开使用")
    try:
        data = read_v4(args.cases, args.root)
        cases, warnings = data.cases, data.warnings
        if args.links and data.single:
            parser.error("--links 需要整个模块")
        if args.summary:
            check_summary(data, args.summary)
        errors, notes = check_design(cases)
        warnings.extend(notes)
    except (OSError, ValueError) as exc:
        if args.json:
            print(json.dumps({"errors": [str(exc)]}, ensure_ascii=False))
        print(f"校验失败：{exc}", file=sys.stderr)
        return 1
    links = {k: str(v) for k, v in data.linked.items()}
    if args.json:
        report = data.report()
        if args.links:
            report["materials"] = links
        if errors:
            report["errors"] = errors
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return int(bool(errors))
    print(f"结构校验通过：V{data.version}，{len(cases)} 条，优先级 {dict(Counter(c['priority'] for c in cases))}")
    for warning in warnings:
        print(f"警告：{warning}")
    for message in errors:
        print(f"用例设计校验失败：{message}", file=sys.stderr)
    if args.details:
        for row in cases:
            display_case(row)
    if args.links:
        for name, path in links.items():
            print(name, path)
    if data.single:
        print("仅校验单条内容与路径，未核对模块重复 ID 或关联材料。")
    if args.summary:
        print("默认总结模板与最终数量检查通过。")
    print("业务覆盖、规则来源、分类粒度与总结一致性仍需语义评审。")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
