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
