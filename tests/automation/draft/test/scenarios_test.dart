import 'package:flutter_test/flutter_test.dart';

import '../support/draft_page.dart';
import '../support/scenarios.dart';

void main() {
  final examples = {
    '状态': verifyDraftNameRules,
    '重开': verifyRenamedDraftAfterReopen,
    '提示': verifyDraftHint,
  };
  for (final entry in examples.entries) {
    testWidgets('单独启动 ${entry.key}', (tester) async {
      await entry.value(await openNewDraft(tester));
    });
  }
}
