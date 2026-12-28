# Flutter 基础

从 `pubspec.yaml`、锁文件、SDK 选择和相邻测试识别项目根。沿用已有工具封装。纯函数使用 `test`，小组件用 `testWidgets`，在宿主验证局部行为。完整应用启动、插件和真实界面走[集成测试](integration-test.md)。不把局部渲染当作应用验收。

## 单文件轻量 PO，无业务编号

先找现有页面对象。没有现成封装时，一个文件就能分开界面查询与业务断言。以下可运行示例要求工程提供 `DraftApp` 和已有的两个键。实际使用先定位现有产品实现，替换导入和定位，不能为证明按钮禁用在测试里自造一个禁用按钮。放在 `test/empty_test.dart`。

```dart
import 'package:draft_example/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class _DraftPage {
  _DraftPage(this._tester);
  final WidgetTester _tester;

  Finder _one(String key) {
    final target = find.byKey(ValueKey(key));
    expect(target, findsOneWidget, reason: '当前页面应唯一命中 $key');
    return target;
  }

  TextField get _field => _tester.widget<TextField>(_one('draft.name'));
  String get name => _field.controller!.text;
  bool get canSave =>
      _tester.widget<ElevatedButton>(_one('draft.save')).onPressed != null;
}

void main() {
  testWidgets('空名称禁用保存 (新建+)', (tester) async {
    await tester.pumpWidget(const DraftApp());
    final page = _DraftPage(tester);
    expect(page.name, isEmpty, reason: '新建页名称应为空');
    expect(page.canSave, isFalse, reason: '名称为空时保存按钮应禁用');
  });
}
```

```sh
dart format test/empty_test.dart
flutter analyze test/empty_test.dart
flutter test --no-pub --machine --name '^空名称禁用保存 \(新建\+\)$' test/empty_test.dart
```

命令假定依赖已就绪。按相同选择再次运行应不依赖上次状态。核实原生完整名和终态，即使退出码为零也须检查实际命中。

已有页面对象时直接复用，只保留测试体。扩展为输入、清空、重开以及多入口共用时见[页面对象与共享场景](page-object.md)。纯函数用 `test` 直接断言返回值，无需构造页面。
