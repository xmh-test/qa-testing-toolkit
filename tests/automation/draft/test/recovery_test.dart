import 'dart:async';

import 'package:flutter_test/flutter_test.dart';

void main() {
  test('准备中断仍逐一释放，失败时列出残留', () async {
    final created = <String>{};
    final errors = <Object>[];
    try {
      for (final value in ['甲', '乙']) {
        created.add(value);
      }
      throw StateError('下一项准备失败');
    } catch (error) {
      errors.add(error);
    } finally {
      for (final value in created.toList().reversed) {
        try {
          if (value == '乙') throw StateError('乙释放失败');
          created.remove(value);
        } catch (error) {
          errors.add(error);
        }
      }
    }
    expect(created, {'乙'}, reason: '清理失败不能阻碍其他资源的回收');
    expect(errors.map((e) => e.toString()), [
      contains('下一项准备失败'),
      contains('乙释放失败'),
    ], reason: '保留原始故障和清理故障');
  });

  test('写入生效但未收到回执时先按唯一键回读', () async {
    final drafts = <String>[];
    Future<void> save() {
      drafts.add('本轮唯一草稿');
      return Completer<void>().future;
    }

    try {
      await save().timeout(Duration.zero);
    } on TimeoutException {
      final matches = drafts.where((e) => e == '本轮唯一草稿');
      expect(matches, hasLength(1), reason: '已生效，不应重发保存');
    }
    expect(drafts, hasLength(1), reason: '超时后不能重复创建');
  });
}
