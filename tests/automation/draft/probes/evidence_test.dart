import 'package:flutter_test/flutter_test.dart';

void main() {
  group('取证', () {
    test('成功', () => expect(1, 1, reason: '计数应为一'));
    test('跳过', () => fail('不得执行'), skip: '示例跳过');
    test('断言与清理', () {
      addTearDown(() => fail('示例清理失败'));
      expect(1, 2, reason: '样例数量应为二');
    });
  });
}
