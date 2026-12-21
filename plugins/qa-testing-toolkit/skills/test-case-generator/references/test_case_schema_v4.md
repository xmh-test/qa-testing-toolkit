# 手工用例 V4 文件协议

新模块默认使用 4.0。一个模块包含一个入口、一份总结、每条用例一个 JSON 对象。读取时可没有总结。仓库、输入分支、项目和模块先确定作用域，再用 `case_id` 关联评审、反馈和历史。不同模块或分支的同名 ID 各自独立。

```text
test_cases/示例项目/记录/
├── module.json
├── 记录_测试用例总结.md
└── cases/
    ├── FP-001_查看记录/
    │   ├── TC-FP001-001.json
    │   └── TC-SMOKE-001.json
    └── FP-002_删除记录/
        └── TC-FP002-001.json
```

## 入口与路径

```json
{
  "schema_version": "4.0",
  "metadata": {
    "artifacts": {"summary": "./记录_测试用例总结.md"}
  }
}
```

- 仓库根目录下可有 `test_cases/` 或 `4-test_cases/` 等数字前缀根目录。随后两级为项目与模块。生成命令的 `--root` 直接指向项目所在的父目录。没有时间戳、平台或批次层。入口不写项目、模块、平台、生成时间、统计及用例索引。
- `metadata.artifacts.summary` 指向一份 Markdown。读取时缺失、为空或文件未找到，保留用例并将总结留空。`metadata.source` 可省略，可为已有相对路径、网址或文字。来源不要求另建文档。`./` 或 `../` 相对入口，普通相对路径兼容仓库根目录。只有唯一目标可以跳转。歧义、越界、符号链接或嵌套仓库需要核对。网址只保留，禁止自动下载或访问本机绝对路径。
- 只递归汇总本模块 `cases/` 的单条用例。功能点首层目录取 `FP-编号_用户目标`，同一编号只能对应一个目录。已知编号但缺可靠名称的迁移可暂用纯编号。目录改名不改变 ID。每个文件名必须逐字等于 `case_id` 加 `.json`，模块内禁止重复、大小写碰撞和非法文件名。沿用既有 ID，不根据 ID 内容猜测功能点。

## 单条用例

```json
{
  "case_id": "TC-FP001-001",
  "functional_point_id": "FP-001",
  "title": "【查看记录】【已有记录】打开记录，显示名称和编号",
  "priority": "P1",
  "case_type": "功能用例",
  "platforms": ["desktop", "mobile"],
  "destructive": false,
  "backend_required": true,
  "tags": ["核心流程"],
  "precondition": ["已有一条示例记录"],
  "steps": [
    {"action": "打开记录列表", "expected": "列表显示名称\n编号可见"},
    {"action": "选择目标记录", "expected": "详情中的编号与列表一致"}
  ],
  "requirement_ids": ["REQ-001"],
  "acceptance_criteria_ids": ["AC-001"]
}
```

| 字段 | 新建规则 |
| --- | --- |
| `case_id`、`functional_point_id` | 稳定唯一编号和实际功能点。生成器允许新增输入暂缺 case_id 并自动追加，落盘后必须存在 |
| `title`、`case_type`、`priority` | 非空标题、已有类型和 P0 至 P3，按[用例规范](common_case_rules.md)设计。旧标题和优先级保留，不能擅自补定级 |
| `platforms` | 非空去重数组，仅 desktop、mobile、web、api。模块适用端取所有有效用例的并集，筛选和分页不改变汇总 |
| `destructive` | 必填布尔值，独立确认是否有破坏性。无法判断时先核对 |
| `backend_required` | 可选布尔值，测试后端时是否需要执行。true 为是，false 为否，缺失为未设置。不能从 api、风险或业务标签推断 |
| `tags` | 可选的自定义业务标签数组，禁止混入适用端和 destructive 标记 |
| `precondition` | 有序文本数组，无前置条件时为空数组 |
| `steps` | 非空对象数组，每项同时有非空 action 和 expected。顺序即步号，多行结果在同一个 expected 内保留换行 |
| `cleanup` | 可选有序文本数组，有明确收尾动作才填写，缺省时不显示清理章节 |
| `requirement_ids`、`acceptance_criteria_ids` | 有依据才写入字符串数组，逐项保留真实追溯 |

不输出 `program`、`module`、`functional_module`、`directory` 或顶层 `expected`。未知扩展不参与统计、展示或评审判定。原始文件和迁移报告用于核对扩展。V4 不在 JSON 中写自动化标记。多端用例在模块总数中只计一次。

## 读取与核对

```sh
python3 scripts/test_case_contract.py "$MODULE" --root "$REPO" --json
python3 scripts/test_case_contract.py "$CASE" --details
python3 scripts/test_case_contract.py "$MODULE" --root "$REPO" --summary "$SUMMARY"
```

单条校验只检查当前对象、文件名和功能点路径。模块级校验检查重复、编号目录冲突、材料与三种技能共同读取的完整集合。`--summary` 用于核实[自动统计](test_case_template_v4.md)，自定义总结按实际内容人工评审。多个项目可分别使用 V3 或 V4，同一模块双入口时暂停并保留原文件。旧数据沿用[V3 入口](test_case_schema_v3.md)，只在用户明确要求时执行[试转换](migration.md)。
