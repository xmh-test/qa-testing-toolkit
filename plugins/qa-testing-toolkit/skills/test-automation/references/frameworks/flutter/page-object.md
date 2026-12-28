# Flutter 页面对象与共享场景

先核对项目已有页面对象和[定位范围](element-location.md)。仅需查询的单个 Widget 可直接用[单文件示例](framework.md)。多个入口验证同一页面时共用实现，每次启动都创建绑定到本轮 `WidgetTester` 的新对象。下面两段分别放在相邻的 `draft_page.dart` 和 `scenarios.dart` 中。

## 页面对象

示例应用在同一编辑器内切换编辑与重开视图。`openNewDraft` 按该工程入口启动应用，`DraftPage` 封装页面内动作和查询。Dart 中以下划线限制驱动和定位细节的可见性，异步动作由调用者等待完成。

```dart
import 'package:draft_example/main.dart' as app;
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Future<DraftPage> openNewDraft(WidgetTester tester) async {
  app.main();
  await tester.pumpAndSettle(
    const Duration(milliseconds: 50),
    EnginePhase.sendSemanticsUpdate,
    const Duration(seconds: 8),
  );
  return DraftPage(tester);
}

class DraftPage {
  DraftPage(this._tester);
  final WidgetTester _tester;

  Finder _one(String key) {
    final target = find.byKey(ValueKey(key));
    expect(target, findsOneWidget, reason: '当前页面应唯一命中 $key');
    return target;
  }

  TextField get _field => _tester.widget<TextField>(_one('draft.name'));
  String get name => _field.controller!.text;
  String? get hint => _field.decoration?.hintText;
  bool get canSave =>
      _tester.widget<ElevatedButton>(_one('draft.save')).onPressed != null;

  Future<void> enterName(String value) async {
    await _tester.enterText(_one('draft.name'), value);
    await _tester.pump();
  }

  Future<void> clearName() => enterName('');

  Future<void> saveAndReopen() async {
    await _tester.tap(_one('draft.save'));
    await _tester.pump();
    await _tester.tap(_one('draft.reopen'));
    await _tester.pump();
  }
}
```

`_one` 每次查找都验证唯一性。`name` 取当前输入控制器的值，`canSave` 读取当前按钮回调是否可用，不能从名称是否为空计算。此样例的动作只需一帧，真实的异步加载要按[等待规则](../../common/assertions.md)等待可观察条件。若保存与重开跨越独立页面，分别封装动作，由流程连接页面。

## 共用草稿判据

场景保留输入前、输入后、清空后三组业务断言。桌面和移动端使用同一组预期。以下文件可由多个入口导入。

```dart
import 'package:flutter_test/flutter_test.dart';

import 'draft_page.dart';

Future<void> verifyDraftNameRules(DraftPage page) async {
  expect(page.name, isEmpty, reason: '新草稿名称应为空');
  expect(page.canSave, isFalse, reason: '空白新草稿应禁止保存');
  await page.enterName('旅行');
  expect(page.name, '旅行', reason: '输入后应显示完整名称');
  expect(page.canSave, isTrue, reason: '有效名称应允许保存');
  await page.clearName();
  expect(page.name, isEmpty, reason: '清空后不应残留名称');
  expect(page.canSave, isFalse, reason: '清空名称后应再次禁止保存');
}

Future<void> verifyRenamedDraftAfterReopen(DraftPage page) async {
  await page.enterName('初稿');
  await page.saveAndReopen();
  expect(page.name, '初稿', reason: '改名前须打开已保存的草稿');
  await page.enterName('改名');
  await page.saveAndReopen();
  expect(page.name, '改名', reason: '再次打开同一草稿应读到新名称');
}

Future<void> verifyDraftHint(DraftPage page) async {
  expect(page.name, isEmpty, reason: '显示提示前名称应为空');
  expect(page.hint, '填写名称', reason: '空白页应显示名称输入提示');
}
```

[集成测试](integration-test.md)通过当前测试回调的驱动打开页面。[Patrol 入口](../patrol/framework.md)传入其应用内驱动。两端分别运行并保留结果，一端缺少最后一项断言时不能以另一端通过来补足。
