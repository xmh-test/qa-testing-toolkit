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
  DraftPage(this.tester);
  final WidgetTester tester;

  Finder _one(String key) {
    final target = find.byKey(ValueKey(key));
    expect(target, findsOneWidget, reason: '当前页面应唯一命中 $key');
    return target;
  }

  TextField get _field => tester.widget<TextField>(_one('draft.name'));
  String get name => _field.controller!.text;
  String? get hint => _field.decoration?.hintText;
  bool get canSave =>
      tester.widget<ElevatedButton>(_one('draft.save')).onPressed != null;

  Future<void> enterName(String value) async {
    await tester.enterText(_one('draft.name'), value);
    await tester.pump();
  }

  Future<void> clearName() => enterName('');

  Future<void> saveAndReopen() async {
    await tester.tap(_one('draft.save'));
    await tester.pump();
    await tester.tap(_one('draft.reopen'));
    await tester.pump();
  }
}
