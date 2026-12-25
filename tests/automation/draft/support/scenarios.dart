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
