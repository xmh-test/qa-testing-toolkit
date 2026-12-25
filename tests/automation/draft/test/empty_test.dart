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
    expect(
      tester.widget<TextField>(field).controller!.text,
      isEmpty,
      reason: '新建页名称应为空',
    );
    expect(
      tester.widget<ElevatedButton>(save).onPressed,
      isNull,
      reason: '名称为空时保存按钮应禁用',
    );
  });
}
