# Flutter 定位与页面读回

用 `find.byKey`、语义或 `find.descendant` 限定列表行和弹窗，先检查 `findsOneWidget`。延迟构建列表用受限的滚动次数，已构建的目标可用 `ensureVisible`。重新查询当前控件，路由退出先等离场结束。普通动画限制 `pumpAndSettle` 时间，持续动画和后台请求用截止时间与业务条件。为定位增加局部语义 Key 前核对已有 Key、焦点与状态，不批量引入 GlobalKey。

## 共用草稿判据

以下是业务函数片段。项目 `DraftPage` 每次通过输入控制器读回当前值，通过按钮真实回调状态读回可用性。`enterName` 与 `clearName` 使用真实交互并等待界面更新。两种入口共享此函数，差异留给打开页面的方法。

```dart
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
```
