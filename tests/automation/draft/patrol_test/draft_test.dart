import 'package:patrol/patrol.dart';

import '../support/draft_page.dart';
import '../support/scenarios.dart';

void main() {
  patrolTest('名称决定保存按钮状态', ($) async {
    await verifyDraftNameRules(await openNewDraft($.tester));
  }, tags: ['case-id-TC-DRAFT-0001', 'smoke']);

  patrolTest('改名后重新打开仍保留新名称', ($) async {
    await verifyRenamedDraftAfterReopen(await openNewDraft($.tester));
  }, tags: ['case-id-TC-DRAFT-0002', 'smoke']);

  patrolTest('空白页显示名称输入提示', ($) async {
    await verifyDraftHint(await openNewDraft($.tester));
  }, tags: ['draft_hint']);
}
