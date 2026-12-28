# Flutter 集成测试与机器事件

核对项目的 `integration_test` SDK 依赖、实际入口、构建配置、原生准备和授权设备。初始化 `IntegrationTestWidgetsFlutterBinding` 后沿项目真实启动顺序恢复存储、依赖、窗口、登录与导航。示例将页面对象和场景放在工程的 `support/` 下，入口为 `integration_test/draft_test.dart`。`openNewDraft` 创建本轮页面对象，共用场景见[草稿判据](page-object.md#共用草稿判据)。

```dart
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import '../support/draft_page.dart';
import '../support/scenarios.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  group('草稿', () {
    testWidgets('名称决定保存按钮状态', (tester) async {
      final page = await openNewDraft(tester);
      await verifyDraftNameRules(page);
    }, tags: ['case-id-TC-DRAFT-0001']);
  });
}
```

确认当前工具支持完整名选择及目标组合后执行。手动运行命令时将输出保留在新文件，标准错误另存。与 [Dart 选择](../dart/registration.md)一致，名称含正则字符时先转义。若命令会扩选，先停止。

```sh
flutter test --machine -d "$DESKTOP_ID" --name '^草稿 名称决定保存按钮状态$' integration_test/draft_test.dart
```

- macOS、Windows 需要实际交互会话、对应原生工具链和获准的焦点及文件访问。Android 核实目标序列号、安装用户和权限。iOS 分开确认模拟器运行时与真机的签名、信任、解锁和开发者模式。设备可见不保证能完成目标动作。
- `--machine` 每行一个事件。按同一进程的 `suite.id`、文件、`test.suiteID`、`test.id`、完整 `name` 关联 `error`、`print` 与 `testDone`。排除已确认的加载与生命周期事件。`testStart` 不能单独证明测试体运行。明确跳过不计启动。装载失败、开始后事件中断、测试自身失败分别说明。保留断言理由与实际值，未知格式不按字符串猜成功。`print` 作为输出单独显示，不能仅凭文本推断失败。若同一条有 `error` 但终态仍是成功，保留双方信息并标明冲突，整轮不能判为通过。
- 单独留存原事件和标准错误。实际路径与选择不符或有额外测试必须报告。编译失败按批次记录，列出因此被阻塞的测试。不要生成虚构的单条失败。

使用[报告转换指南](../../tools/reporting.md)转换时，`format: flutter` 对应一个进程的一份事件流，`entry` 是套件的项目相对路径，`name` 是完整原生名。若事件包含绝对路径，本地临时索引中可指定批次的 `project_root`，该字段不会自动写入摘要。分享事件文件前须另行脱敏。

集成测试基础指南参考 [Flutter 官方技能](https://github.com/flutter/agent-plugins/blob/main/skills/flutter-add-integration-test/SKILL.md)，实际工程与本地工具能力优先。
