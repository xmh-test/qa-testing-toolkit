---
name: test-automation
description: 在有源码的项目中，根据需求、业务用例或已有测试编写、重构、审查、调试和运行自动化测试，分析失败并生成本地回归报告。适用于测试架构、页面对象、测试数据、业务断言和精确选例。按项目框架加载指南，提供 Flutter 与 Patrol 示例。
---

# 自动化测试

交付离开技能后仍能直接运行的原生测试。仅编写业务文档、手工操作成品或整理问题时，不主动开发或执行测试。

## 先确定范围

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

## 按需读取

每次只选影响决策的专题。

- 一句话写简单测试，先读相应框架基础及[断言与等待](references/common/assertions.md)，无需编号与版本。多种资料、表格或目录看[用例输入](references/common/case-inputs.md)。业务编号、版本或跨端复用读[业务依据](references/common/business-cases.md)。
- 组织入口或提取流程看[架构](references/common/test-architecture.md)，复杂界面看[页面对象](references/common/page-object.md)。只修定位读[定位与唯一性](references/common/element-location.md)、相应框架定位与[诊断](references/common/debugging.md)。涉及应用、依赖或启动路径时读[改动边界](references/common/code-change-policy.md)。
- 环境、目标或账号未明时看[配置](references/common/configuration.md)。有写入、前置或恢复责任时看[夹具](references/common/fixtures.md)。运行、选例或复跑看[执行](references/common/execution.md)。失败分析读[诊断](references/common/debugging.md)。
- 仅核对报告先看[报告、统计与证据](references/common/reporting.md)，需要解释原生格式再查对应框架。需要独立记录改动和本地问题时可用[变更模板](assets/changes-template.md)和[问题模板](assets/defect-template.md)。

### 框架专题

| 情况 | 阅读 |
| --- | --- |
| Dart 组名、标签和变体 | [原生注册](references/frameworks/dart/registration.md) |
| Flutter 工程、单元或 Widget 测试 | [基础与无编号示例](references/frameworks/flutter/framework.md) |
| Flutter 启动、选例和机器事件 | [集成测试](references/frameworks/flutter/integration-test.md) |
| Flutter 定位、绑定或跨应用动作 | [Finder 与列表](references/frameworks/flutter/element-location.md) · [调试与探索](references/frameworks/flutter/debugging.md) · [宿主辅助](references/frameworks/flutter/host-actions.md) |
| Patrol 工程、原生结果或权限操作 | [基础与结果](references/frameworks/patrol/framework.md) · [原生操作](references/frameworks/patrol/native-actions.md) |
| 只复跑 Patrol 某条 | 先看执行和[精确选例](references/frameworks/patrol/selection.md)。涉及系统交互或写入再看原生操作或夹具 |

没有专门指南时沿用项目现有做法，注明未核实能力。增加框架时补齐探测、入口、准备与清理、精确选例、调试、证据和限制。

## 验证与交付

遵守上表的任务边界。代码改动先做指定文件的格式和静态检查，仅获准运行时做最小行为验证，按需覆盖受影响的调用者。无法精确区分时列出候选与原因。缺设备仍可交付代码和静态结果，注明未实测目标。

列出文件位置、原生复跑方法、实际范围、结果和剩余风险。分开说明检查通过、测试体执行、业务结论与环境恢复。正式验收和批量回归默认附离线报告，已有完整报告直接核验。调试简报即可，纯编写或审查无需报告。
