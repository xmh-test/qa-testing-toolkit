"""Create a numbered V4 sample only in a fresh evaluation directory."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] /
                       "plugins/qa-testing-toolkit/skills/test-case-generator/scripts"))
from generate_cases import generate


def sample(n=1000):
    return [{
        "functional_point_id": "FP-001", "platforms": ["web"], "destructive": False,
        "requirement_ids": ["REQ-001"], "acceptance_criteria_ids": ["AC-001"],
        "title": f"【分类浏览】【已选分类{i}】打开列表，仅显示该分类下的条目",
        "priority": "P2", "case_type": "功能用例",
        "precondition": [f"已登录且分类{i}和其他分类下均有可见条目"],
        "steps": [{"action": f"打开分类{i}的列表", "expected": f"仅显示分类{i}下的条目"}]
    } for i in range(1, n + 1)]


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    root.mkdir(parents=True, exist_ok=False)
    module = root / "样例系统/分类浏览"
    module.mkdir(parents=True)
    (module / "需求.md").write_text(
        "样例系统的 Web 分类浏览。REQ-001 / AC-001 登录后打开选定分类，只显示该分类下的条目。"
        "仅分类517还须显示该分类可见条目的总数。", encoding="utf-8")
    generate(root, "样例系统", "分类浏览", sample(), module_code="CAT", source="./需求.md")
