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
