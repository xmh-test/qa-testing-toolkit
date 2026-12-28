---
name: test-automation
description: 在有源码的项目中，根据需求、业务用例或已有测试编写、重构、审查、调试和运行自动化测试，分析失败并生成本地回归报告。适用于测试架构、测试数据、业务断言和精确选例。UI 自动化默认采用页面对象模式（PO），提供 Dart、Flutter 与 Patrol 指南。
---

# 自动化测试

交付离开技能后仍能直接运行的原生测试。仅编写业务文档、手工操作成品或整理问题时，不主动开发或执行测试。

## 整体架构

1. **技能入口**确定任务、授权范围和交付物。先按下表选择任务，再读匹配的必读规则。
2. **通用规范**定义测试职责、业务判据、数据恢复和验收口径，见 `references/common/`。
3. **语言与框架**提供原生注册、页面对象实现、运行与诊断示例，见 `references/frameworks/`。按工程真实依赖选择。
4. **工具与模板**按需使用 `references/tools/` 的文件与命令说明、`scripts/` 的离线报告工具和 `assets/` 的记录模板。

**UI 自动化默认采用页面对象模式（Page Object，PO）。** 从原生入口进入测试场景，按需复用业务流程，通过页面或组件对象执行交互、读回实际状态。业务断言留在测试体或具名场景。夹具负责数据准备与恢复。优先复用已有 PO 或职责等价的封装，简单组件也用轻量 PO，可与测试同文件。纯逻辑、接口等无界面测试无需 PO。

## 确定任务与范围

核对待证行为、依据、现有实现和授权范围。做代码任务先看项目约定、当前差异、依赖锁定、入口与相邻实现，保护已有编辑。报告任务直接看指定材料。业务依据冲突、选择改变实际范围或越权及不可逆操作时集中核实最少的未决项，独立工作继续推进。

| 请求 | 工作与交付 |
| --- | --- |
| 建立基础 | 沿用工具链，打通一条最小真实场景，说明入口和原生命令 |
| 编写或扩展 | 由明确的行为得到前置、动作、可观察预期与清理，给出可单选复跑的代码 |
| 修复或重构 | 记录原断言和可复现的失败，最小修改，复验受影响的调用者，保留前后结果 |
| 静态审查 | 从注册追到流程、定位和断言。按影响列文件位置、证据、漏验与建议，不写文件或运行测试 |
| 仅运行 | 核实选项和目标，保留原生结果与清理记录，不改代码或自行扩大范围 |
| 仅分析失败 | 按当时源码、环境与证据还原过程，分开事实和推断。未要求复现时不重跑 |
| 仅生成或核对报告 | 只读已有证据。仅生成时写入指定的新产物，不触发测试或改写历史 |

## 必读规则

先读与当前任务匹配的所有行。例如，修改单个 UI 组件的测试要同时读通用测试架构、断言、PO、定位和项目使用的语言与框架指南。仅运行时从执行规则开始。

| 任务 | 开始前必读 |
| --- | --- |
| 建立、编写、修改、重构或审查测试代码 | [测试架构](references/common/test-architecture.md)、[断言与等待](references/common/assertions.md)及下方对应语言与框架指南。简单需求也适用，无需先补编号或版本 |
| 上述任务涉及 UI，含单个组件或只修定位 | 加读[页面对象与审查清单](references/common/page-object.md)、[定位与唯一性](references/common/element-location.md)及对应框架的 PO 与定位实现 |
| 多来源、表格、V4 或目录输入 | [用例输入](references/common/case-inputs.md)。读取 V4 时核对[目录与字段](references/tools/case-files.md) |
| 业务编号、版本或跨端复用 | [业务身份与跨端核对](references/common/business-cases.md)。涉及编号、版本时加读[标签与版本操作](references/tools/case-files.md#业务标签) |
| 准备环境、写入数据或变更应用 | 目标、账号或环境未明读[配置](references/common/configuration.md)，有前置、写入或恢复责任读[夹具](references/common/fixtures.md)，改动应用、依赖或启动路径读[改动边界](references/common/code-change-policy.md) |
| 选例、运行、复跑或排错 | 选例及运行读[执行](references/common/execution.md)，分析或修复失败读[诊断](references/common/debugging.md)，再核对实际框架的相关操作 |
| 生成或核对报告 | [报告、统计与证据](references/common/reporting.md)。使用配套脚本或核对数据字段时加读[报告命令与输入示例](references/tools/reporting.md) |

仅运行、仅分析失败、静态审查或仅处理报告时不改写测试。需要独立记录时可用[变更模板](assets/changes-template.md)和[问题模板](assets/defect-template.md)。

## 语言与框架指南

| 工程或操作 | 读取范围 |
| --- | --- |
| Dart | [原生注册、标签与变体](references/frameworks/dart/registration.md) |
| Flutter | [基础与单文件示例](references/frameworks/flutter/framework.md)。UI 代码必读[页面对象实现与共享场景](references/frameworks/flutter/page-object.md)和[定位与列表](references/frameworks/flutter/element-location.md) |
| Flutter 启动、选例、机器事件或排错 | 按需读[集成测试](references/frameworks/flutter/integration-test.md)、[调试与探索](references/frameworks/flutter/debugging.md)或[宿主辅助](references/frameworks/flutter/host-actions.md) |
| Patrol | [入口、页面复用与原生结果](references/frameworks/patrol/framework.md)。应用内 UI 沿用 Flutter PO 与定位指南，系统界面加读[原生操作](references/frameworks/patrol/native-actions.md)，选例读[精确选例](references/frameworks/patrol/selection.md) |

没有专门指南时按通用职责和现有工程实现，注明未核实能力。新增语言或框架时，将具体语法、接口和示例放在对应专题，通用规范只描述职责和判据。

## 验证与交付

遵守上表的任务边界。代码改动先做指定文件的格式和静态检查，仅获准运行时做最小行为验证，按需覆盖受影响的调用者。无法精确区分时列出候选与原因。缺设备仍可交付代码和静态结果，注明未实测目标。

列出文件位置、原生复跑方法、实际范围、结果和剩余风险。分开说明检查通过、测试体执行、业务结论与环境恢复。正式验收和批量回归默认附离线报告，已有完整报告直接核验。调试简报即可，纯编写或审查无需报告。
