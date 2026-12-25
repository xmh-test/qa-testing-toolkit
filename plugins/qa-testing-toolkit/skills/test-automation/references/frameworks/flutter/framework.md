# Flutter 基础

从 `pubspec.yaml`、锁文件、SDK 选择和相邻测试识别项目根。沿用已有工具封装。纯函数使用 `test`，小组件用 `testWidgets`，在宿主验证局部行为。完整应用启动、插件和真实界面走[集成测试](integration-test.md)。不把局部渲染当作应用验收。

## 一句话，无业务编号

以下可运行示例要求工程提供 `DraftApp` 和已有的两个键。实际使用先定位现有产品实现，替换导入和定位，不能为证明按钮禁用在测试里自造一个禁用按钮。放在 `test/empty_test.dart`。

```dart
import 'package:draft_example/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('空名称禁用保存 (新建+)', (tester) async {
    await tester.pumpWidget(const DraftApp());
    final field = find.byKey(const ValueKey('draft.name'));
    final save = find.byKey(const ValueKey('draft.save'));
    expect(field, findsOneWidget, reason: '新建页应有唯一名称输入框');
    expect(save, findsOneWidget, reason: '新建页应有唯一保存按钮');
    expect(tester.widget<TextField>(field).controller!.text, isEmpty,
        reason: '新建页名称应为空');
    expect(tester.widget<ElevatedButton>(save).onPressed, isNull,
        reason: '名称为空时保存按钮应禁用');
  });
}
```

```sh
dart format test/empty_test.dart
flutter analyze test/empty_test.dart
flutter test --no-pub --machine --name '^空名称禁用保存 \(新建\+\)$' test/empty_test.dart
```

命令假定依赖已就绪。按相同选择再次运行应不依赖上次状态。核实原生完整名和终态，即使退出码为零也须检查实际命中。
