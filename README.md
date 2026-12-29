# QA Testing Toolkit

面向中文软件测试工作流的 Codex/ChatGPT 插件集合，提供需求分析、测试资产导出、自动化测试开发与回归、已确认问题的缺陷整理与提交能力。

## 包含的 skills

| Skill | 用途 |
| --- | --- |
| `test-requirements-analyst` | 分析 PRD 和需求，输出可追溯的测试设计输入与需求缺口 |
| `test-ui-designer` | 仅有 Figma/HTML 设计稿时，提取测试功能和证据，衔接常规用例生成 |
| `test-plan` | 生成或更新结构化测试计划 |
| `test-case-generator` | 通用用例设计，按上下文引用场景扩展，按模块生成或更新 V4 单条用例及总结 |
| `test-case-reviewer` | 评审用例结构、覆盖、可执行性及业务规则依据 |
| `test-case-to-sheets` | 按需聚合手工用例模块并导出 Excel |
| [`test-automation`](plugins/qa-testing-toolkit/skills/test-automation/SKILL.md) | 基于源码编写、审查、调试和运行自动化测试，核对业务预期，生成本地报告 |
| `test-bug-submit` | 查重后提交飞书项目缺陷，同一问题补充已有 Bug，已解决或已关闭且再次复现时重开，写后回读校验 |

## 维护测试资产

手工用例只支持带模块编码和流水号的 [V4 目录与字段](plugins/qa-testing-toolkit/skills/test-case-generator/references/test_case_schema_v4.md)。模块以 `module.json` 为入口，有分类的明细保存在 `cases/功能点编号_名称/用例ID.json`，无分类的明细保存在 `cases/用例ID.json`，同一模块支持两种布局。新建时维护一份 Markdown 总结，可直接引用已有需求。汇总文件、缺少编码或流水高位的入口会报错，原文件保持不变。

用 `module_code` 和 `last_case_no` 维护全模块流水，如 `TC-REC-0001`。删除后不回收编号，移动功能点时保留编号。查看[模块编号与项目校验](plugins/qa-testing-toolkit/skills/test-case-generator/references/module-numbers.md)了解历史占号和并行冲突。

按需使用[目录与入口识别](plugins/qa-testing-toolkit/skills/test-case-generator/references/git-integration.md)、[局部更新检查](plugins/qa-testing-toolkit/skills/test-case-generator/references/incremental-update.md)和[只读评审反馈](plugins/qa-testing-toolkit/skills/test-case-generator/references/review-feedback.md)。仅明确要求时读取评论。

自动化测试可从一句需求、既有测试或业务用例开始。UI 自动化默认复用或创建[页面对象](plugins/qa-testing-toolkit/skills/test-automation/references/common/page-object.md)，简单组件可与测试同文件，纯逻辑与接口测试无需页面对象。有明确编号时按[业务用例与版本](plugins/qa-testing-toolkit/skills/test-automation/references/common/business-cases.md)处理。参见[可复验示例](tests/automation/README.md)。

## 选择测试执行方式

| 需求 | 技能 | 前提与交付 |
| --- | --- | --- |
| 编写自动化测试、复现失败或仅重建报告 | [`test-automation`](plugins/qa-testing-toolkit/skills/test-automation/SKILL.md) | 使用工程已有框架与工具链。提供 Dart、Flutter、Patrol 指南，报告可单独离线生成。 |
| 拿成品和现有用例，通过界面操作完成黑盒验证或续测 | [`test-executor`（已禁用）](plugins/qa-testing-toolkit/disabled-skills/test-executor/SKILL.md) | 通过 Computer Use 操作成品，保存执行断点、证据、Excel 和测试总结。源码保留供开发验证。 |

插件只从 `skills/` 加载技能。Computer Use 执行技能保存在 `disabled-skills/test-executor/`，完成验证后可将目录移回 `skills/` 恢复加载。

### 自动化测试调用示例

- “使用 `$test-automation`，按业务用例编写两端测试，沿用现有 PO，只做静态检查。”
- “使用 `$test-automation`，只复现草稿改名后首次打开失败的问题，保留日志，不改代码。”
- “使用 `$test-automation`，在指定桌面和手机上运行草稿回归，保留所有尝试并生成离线报告。”
- “使用 `$test-automation`，仅根据现有证据重建报告，检查两台同系统设备的重试是否分开。”

## 安装

添加公开 marketplace：

```bash
codex plugin marketplace add xmh-test/qa-testing-toolkit
```

安装并启用插件：

```bash
codex plugin add qa-testing-toolkit@qa-testing-toolkit
```

安装或更新后请新建一个 Codex 任务，确认技能列表中出现 `test-automation`。

建议只保留一种技能来源；若工作区还有同名独立技能，应同步更新或移除旧副本，避免加载不同规范。

## 最近更新

[查看完整变更日志](CHANGELOG.md)

### 0.14.1 · 界面自动化默认采用页面对象

- [自动化测试入口](plugins/qa-testing-toolkit/skills/test-automation/SKILL.md)列出技能架构和各类任务的必读规则。编写 UI 测试优先复用已有页面对象，简单组件也可以使用同文件的轻量页面对象。
- 页面对象负责交互和读取实际状态，业务断言由测试体或场景完成。通用规范与具体实现分开维护，详见 [Flutter 页面对象示例](plugins/qa-testing-toolkit/skills/test-automation/references/frameworks/flutter/page-object.md)。现有测试无需批量改写。

### 0.14.0 · 独立自动化测试技能与离线验收报告

- **调用迁移**　将 `$test-flutter-integration` 改为 `$test-automation`。从一句需求、业务用例或已有代码开始编写、审查和运行原生测试，无需接入外部测试平台。
- 提供 Dart、Flutter 和 Patrol 指南。支持无编号测试、可选的单条业务版本、跨端预期核对、精确选例和失败复跑。升级不会改写已有测试代码。
- 离线报告分开记录原生结果、各设备的验收情况和每次尝试。保留失败与清理记录，支持筛选和证据检查。旧版摘要可继续读取。

### 0.13.0 · 跨端用例一致性校验与 V4 工具精简

- 生成、增量更新和评审统一检查跨端重复和预期差异。相同操作只写一次，各端预期或流程不同时拆分用例并在标题标明差异。
- 用例生成技能精简为 9 个脚本、5 个命令入口。扫描模块改用 `check_project.py --scan`，核对需求和总结改用 `test_case_contract.py --links`。
- **升级前请确认**所有模块已采用带 `module_code` 和 `last_case_no` 的 V4。已移除旧格式兼容、迁移和旧编号对照功能。升级不会自动改写用例。

## 技能命名

全部技能名称和目录统一以 `test-` 开头。需求分析使用 `test-requirements-analyst`，UI 设计分析使用 `test-ui-designer`。显式调用请使用新名称；其余技能名称和功能保持不变。

## UI 功能测试设计

使用示例：“没有 PRD，请根据这些 Figma 页面（或 HTML 原型）提取测试功能，编写测试用例并导出 Excel。”

新技能按六个维度提取：页面入口、用户目标、操作反馈、数据约束、状态分支、对象影响。按独立目标聚合功能，不将控件机械转成用例。规则标注已明确、部分明确或待确认，并保留节点/文件证据。

根据明确功能意图设计操作、反馈及结果链路。已有功能的失败不误报、对象不串用、资源不误伤等通用质量目标可以形成异常用例；未知专有策略单列候选并确认。区分规则缺口与执行准备缺口：确定用例进入 JSON，环境尚未就绪时记录具体准备事项。未确认候选不混入 JSON 或 Excel，不计入确定覆盖。新建和修订均使用带模块编号的 V4。

默认交付 UI 测试依据；要求新建用例时继续生成 V4 JSON 与总结，Excel 按需导出。仅提取请求不自动生成全部产物，既有 PRD 流程不变。

本技能负责测试设计，不执行程序或判断界面还原度。HTML 实现不能作为验证自身正确性的唯一基准。Figma 读取依赖可用连接器和权限；访问不足时说明可读范围。

## 数据与工作流

八个已启用的技能按用户任务选用，不强制跑完整链路。用例设计默认生成 JSON 明细和 Markdown 总结，内部自检不额外输出评审报告；Excel 按需导出。缺陷提交独立使用，不自动执行测试、验证问题或转换用例数据。

同一模块默认维护一套当前用例产物，使用稳定文件名并沿用已确认的 JSON 和关联总结。接入平台时按项目和模块目录确定唯一入口，遇到其他用例入口时停止并核对。另存、归档或分批按用户明确要求处理。

生成与更新默认在本地完成。接入 Agent Case Manager 或用户要求 Git 操作时，按需读取 [Git 与项目接入](plugins/qa-testing-toolkit/skills/test-case-generator/references/git-integration.md)。用户明确要求查看或处理评论时另读 [评审反馈处理](plugins/qa-testing-toolkit/skills/test-case-generator/references/review-feedback.md)。从 [用例生成技能目录](plugins/qa-testing-toolkit/skills/test-case-generator/SKILL.md) 按任务选择以下五个命令。另有四个内部模块，分别负责 V4 读取、编号规则、设计一致性和总结。

```sh
python3 scripts/check_project.py --scan --root "$ROOT"
python3 scripts/generate_cases.py --root "$ROOT" --project "$PROJECT" --module "$MODULE" --put "$DRAFT" --dry-run
python3 scripts/test_case_contract.py "$ENTRY" --root "$ROOT" --links --json
python3 scripts/check_case_update.py "$BEFORE_MODULE" "$AFTER_MODULE" --json
python3 scripts/read_review_feedback.py --feedback-file "$FEEDBACK_JSON" --cases "$ENTRY" --status open
```

V4 每步可写 `execution_methods`，按[推荐执行方式](plugins/qa-testing-toolkit/skills/test-case-generator/references/common_case_rules.md#推荐执行方式)选择后端单元、后端接口、前端单元或前端组件测试，支持多选。空数组表示已分析且无需在四层单独验证，字段缺失为未分析。`backend_required` 保留独立三态。旧用例无需回填。

Excel 保留前 19 列，在第 20 列按步号显示推荐执行方式。动作和预期按相同步号对齐，清理动作单列。标题使用 `【功能分类】【场景摘要】核心操作，预期结果`，一条用例围绕一个独立验证目标。

如需核对未升级的历史资产，请在隔离副本中使用支持该格式的历史发布版本。当前命令不提供格式转换、重编号或编号映射。自动化执行报告沿用各自的记录协议。

生成器、评审器、导出器共享数据校验；结构通过不代表业务覆盖完整。技能应整体安装，不能单独复制依赖共享脚本的导出器。

开发回归检查：

```bash
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s plugins/qa-testing-toolkit/disabled-skills/test-executor/scripts -p 'test_*.py' -v
```

扩展选择的合成行为场景和试跑边界见[场景扩展行为回归](tests/extension_selection_scenarios.md)；自动结构/导出检查不能代替按真实需求复核适用风险。

## 更新

```bash
codex plugin marketplace upgrade qa-testing-toolkit
codex plugin add qa-testing-toolkit@qa-testing-toolkit
```

## 目录结构

```text
.
├── AGENTS.md
├── CHANGELOG.md
├── .agents/plugins/marketplace.json
└── plugins/qa-testing-toolkit/
    ├── .codex-plugin/plugin.json
    └── skills/
```

## 作者

Xu Minghong — xuminghong@miniscloud.com
