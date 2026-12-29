# 手工用例 V4 文件协议

手工用例仅使用带模块编码和流水号的 4.0 格式。一个模块包含一个入口、一份总结、每条用例一个 JSON 对象。读取时可没有总结。仓库、输入分支、项目和模块先确定作用域，再用 `case_id` 关联评审、反馈和历史。编号在同仓库、同一输入分支的项目内唯一，不同项目可独立使用相同编码。

```text
test_cases/示例项目/记录/
├── module.json
├── 记录_测试用例总结.md
└── cases/
    ├── TC-REC-0004.json
    ├── FP-001_查看记录/
    │   ├── TC-REC-0001.json
    │   └── TC-REC-0002.json
    └── FP-002_删除记录/
        └── TC-REC-0003.json
```

## 入口与路径

```json
{
  "schema_version": "4.0",
  "module_code": "REC",
  "last_case_no": 4,
  "metadata": {
    "artifacts": {"summary": "./记录_测试用例总结.md"}
  }
}
```

- `module_code` 和 `last_case_no` 必须同时在 `module.json` 顶层声明，缺任一字段或放在 `metadata` 内均拒绝。
- 模块编码匹配 `[A-Z]{3,8}`。项目内唯一，创建后固定，目录改名仍沿用，退役不重用。流水高位是非负 JSON 整数，禁止布尔值和小数，不得低于已分配最大值，删除后不回退。高位不是现存用例数。
- `TC-REC-0001` 由固定前缀、模块编码、正整数流水组成。至少四位，从 `9999` 自然扩到 `10000`。禁止零号、额外前导零和大小写变体。所有功能点共用模块流水，新增从高位加一。先按真实 `functional_point_id`、再按 `case_id` 数字自然排序，最后用原串打破平局。移动功能点保留原 ID。
- 生成、历史占号和并行检查按[模块编号](module-numbers.md)执行。
- 仓库根目录下可有 `test_cases/` 或 `4-test_cases/` 等数字前缀根目录。随后两级为项目与模块。生成命令的 `--root` 直接指向项目所在的父目录。没有时间戳、平台或批次层。入口不写项目、模块、平台、生成时间、统计及用例索引。
- `metadata.artifacts.summary` 指向一份 Markdown。读取时缺失、为空或文件未找到，保留用例并将总结留空。`metadata.source` 可省略，可为已有相对路径、网址或文字。来源不要求另建文档。`./` 或 `../` 相对入口，普通相对路径兼容仓库根目录。只有唯一目标可以跳转。歧义、越界、符号链接或嵌套仓库需要核对。网址只保留，禁止自动下载或访问本机绝对路径。
- 只递归汇总本模块 `cases/` 的单条用例。没有分类的用例直接存为 `cases/<case_id>.json`，省略 `functional_point_id` 和功能点名称，不写空串、null 或占位值。只写当前 `case_id`，不在单条文件附带旧编号。无分类与有分类可混合，先排有分类，再按 ID 自然排序无分类。全部无分类时统计 0 个功能点。
- 有分类的用例必须在功能点目录内，且 `functional_point_id` 与实际目录一致。首层目录取 `FP-编号_用户目标`，同一编号只能对应一个目录。名称待确认时可只用功能点编号。目录改名不改变 ID。每个文件名必须逐字等于 `case_id` 加 `.json`，模块内禁止重复、大小写碰撞和非法文件名。沿用既有 ID，不根据 ID 内容猜测功能点。

## 单条用例

```json
{
  "case_id": "TC-REC-0001",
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
    {"action": "打开记录列表", "expected": "列表显示名称\n编号可见", "execution_methods": ["frontend_component"]},
    {"action": "选择目标记录", "expected": "详情中的编号与列表一致", "execution_methods": []}
  ],
  "requirement_ids": ["REQ-001"],
  "acceptance_criteria_ids": ["AC-001"]
}
```

| 字段 | 新建规则 |
| --- | --- |
| `case_id`、`functional_point_id` | 稳定唯一编号必填，有分类时才填写实际功能点编号。新增输入可省略 case_id，由生成器分配后写入 |
| `title`、`case_type`、`priority` | 非空标题、已有类型和 P0 至 P3，按[用例规范](common_case_rules.md)设计。旧标题和优先级保留，不能擅自补定级 |
| `platforms` | 非空去重数组，仅 desktop、mobile、web、api。模块适用端取所有有效用例的并集，筛选和分页不改变汇总 |
| `destructive` | 必填布尔值，独立确认是否有破坏性。无法判断时先核对 |
| `backend_required` | 可选布尔值，测试后端时是否需要执行。true 为是，false 为否，缺失为未设置。不能从 api、风险或业务标签推断 |
| `tags` | 可选的自定义业务标签数组，禁止混入适用端和 destructive 标记 |
| `precondition` | 有序文本数组，无前置条件时为空数组 |
| `steps` | 非空对象数组，每项同时有非空 action 和 expected。顺序即步号，多行结果在同一个 expected 内保留换行 |
| `steps[].execution_methods` | [推荐执行方式](common_case_rules.md#推荐执行方式)，可选的去重字符串数组，仅允许 `backend_unit`、`backend_api`、`frontend_unit`、`frontend_component`。`[]` 为已分析且无需在这四层单独验证，缺失为未分析。禁止 null、空串、重复或其他值 |
| `cleanup` | 可选有序文本数组，有明确收尾动作才填写，缺省时不显示清理章节 |
| `requirement_ids`、`acceptance_criteria_ids` | 有依据才写入字符串数组，逐项保留真实追溯 |

不输出 `program`、`module`、`functional_module`、`directory`、顶层 `expected` 或顶层 `execution_methods`。未知扩展不参与统计、展示或评审判定。局部修订保留未涉及的扩展字段。V4 仅在步骤中记录推荐方式，不写测试代码标识、映射或运行状态。多端用例在模块总数中只计一次。

`--details` 按实际步号显示建议。三种技能的 `--json` 结果保留步骤原值，并在报告的 `execution_method_steps` 中按用例 ID 汇总每种推荐方式对应的步号（从 1 开始）。没有推荐项时查原步骤区分 `[]` 和未分析。此索引不写回用例。

## 读取与核对

```sh
python3 scripts/test_case_contract.py "$MODULE" --root "$REPO" --json
python3 scripts/test_case_contract.py "$CASE" --details
python3 scripts/test_case_contract.py "$MODULE" --root "$REPO" --summary "$SUMMARY"
```

单条校验读取所属入口，核对当前对象、文件名、编码前缀、高位及实际路径与是否分类的一致性。模块级校验检查重复、编号目录冲突、材料与三种技能共同读取的完整集合。`--summary` 用于核实[自动统计](test_case_template_v4.md)，自定义总结按实际内容人工评审。整模块检查可加 `--links --json` 输出关联材料。遇到汇总用例或缺少模块编号的入口时报告错误，保留原文件。
