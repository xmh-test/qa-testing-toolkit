"""Create only synthetic trial inputs in a fresh evaluation directory."""
import json
from pathlib import Path
import sys


def sample(n=1000):
    return {
        "schema_version": "3.0",
        "metadata": {"program": "样例系统", "module": "分类浏览", "platform": "web",
                     "generated_at": "2026-10-21 12:00:00", "source": "./需求.md",
                     "artifacts": {"summary": None}},
        "cases": [{
            "case_id": f"TC-FP001-{i:03}", "functional_point_id": "FP-001",
            "requirement_ids": ["REQ-001"], "acceptance_criteria_ids": ["AC-001"],
            "title": f"【分类浏览】【已选分类{i}】打开列表，仅显示该分类下的条目",
            "directory": "样例系统|web|分类浏览", "functional_module": "分类浏览",
            "tags": ["web"], "priority": "P2", "case_type": "功能用例",
            "precondition": f"1. 已登录且分类{i}和其他分类下均有可见条目",
            "steps": f"1. 打开分类{i}的列表", "expected": f"1. 仅显示分类{i}下的条目"
        } for i in range(1, n + 1)]
    }


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=False)
    (root / "cases.json").write_text(json.dumps(sample(), ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "需求.md").write_text(
        "样例系统的 Web 分类浏览。REQ-001 / AC-001 登录后打开选定分类，只显示该分类下的条目。"
        "仅分类517还须显示该分类可见条目的总数。", encoding="utf-8")
