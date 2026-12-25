import 'package:flutter_test/flutter_test.dart';

import '../patrol_test/draft_test.dart' as native;

void main() {
  if (!const bool.fromEnvironment('PATROL_TEST_DISCOVERY')) {
    throw StateError('仅允许注册发现，不执行移动端测试');
  }
  group('发现', native.main);
}
