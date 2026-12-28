import 'package:draft_example/main.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/draft_page.dart';

void main() {
  testWidgets('空名称禁用保存 (新建+)', (tester) async {
    await tester.pumpWidget(const DraftApp());
    final page = DraftPage(tester);
    expect(page.name, isEmpty, reason: '新建页名称应为空');
    expect(page.canSave, isFalse, reason: '名称为空时保存按钮应禁用');
  });
}
