# Patrol 工程和原生证据

核对依赖锁定、CLI、测试目录和文件后缀、应用标识、原生测试目标、构建风味、签名及授权设备。使用项目已配置的 `patrolTest` 启动路径和绑定，不能混入其他测试绑定。

## 复用应用内页面对象

在 `patrolTest` 内将 `$.tester` 传给[应用内的开页方法](../flutter/page-object.md)，用本次创建的 `DraftPage` 调用[共用草稿判据](../flutter/page-object.md#共用草稿判据)。系统界面由独立的[原生操作](native-actions.md)处理。示例假定辅助文件放在 `support/` 中，以下是 `patrol_test/draft_test.dart` 的三个入口。

```dart
import 'package:patrol/patrol.dart';

import '../support/draft_page.dart';
import '../support/scenarios.dart';

void main() {
  patrolTest('名称决定保存按钮状态', ($) async {
    await verifyDraftNameRules(await openNewDraft($.tester));
  }, tags: ['case-id-TC-DRAFT-0001', 'smoke']);

  patrolTest('改名后重新打开仍保留新名称', ($) async {
    await verifyRenamedDraftAfterReopen(await openNewDraft($.tester));
  }, tags: ['case-id-TC-DRAFT-0002', 'smoke']);

  patrolTest('空白页显示名称输入提示', ($) async {
    await verifyDraftHint(await openNewDraft($.tester));
  }, tags: ['draft_hint']);
}
```

## 原生结果

宿主发现只证明注册与选择，不能计作真实运行。记录本轮原生测试目标、文件、实际名称和设备，保留异常与清理情况。Android 使用工程已有明确关联的结构化结果。Apple 目标已有结果包时可按本机帮助核实 `xcrun xcresulttool get test-results tests --path "$BUNDLE"`，保留原包并导出新的脱敏副本。从 `devices` 和 `testNodes` 核对目标、分组及 `Test Case` 节点。框架可能截短、重命名或合并条目，必须核对真实节点标识，无法一一对应时保留批次证据，不按顺序分发。

使用[报告转换指南](../../tools/reporting.md)的 `format: xctest` 时，限定单个设备和配置。`entry` 是测试包名，`name` 是实际 `nodeIdentifier`。`target` 对应脱敏后的 `deviceId`，另有别名时用批次的 `native_device` 核对。此读取方式只在宿主 XCTest 样本上核过，使用移动端结果前先对照实际导出结构。

逐层核对测试计划、测试包、套件及单条终态。容器的失败能完整归到失败子项时，按正常失败和复跑处理。容器另有错误消息、未知或缺失终态、失败无对应子项，或与子项矛盾时，保留单条原生结果并单列未解决的批次问题。
