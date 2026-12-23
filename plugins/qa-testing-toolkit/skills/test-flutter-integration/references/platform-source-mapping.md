# Flutter 源码关联

## 文件级依据

接入测试平台的独立 Dart 测试入口每个文件只使用一个模块入口和一个用例仓库提交。按[版本核对流程](case-version-check.md)确认后，将完整小写提交 SHA 和仓库相对路径放在文件头、import 之前。路径用正斜杠。以下为合成示例，替换占位值和控件。

```dart
// acm-cases-commit: <用例仓库完整提交SHA>
// acm-cases-path: test_cases/样例/回执/module.json

import 'package:flutter_test/flutter_test.dart';
import 'acm_assertions.dart';

void main() {
  testWidgets('ARCHIVE-01 receipt', (tester) async {
    // 复用项目夹具，执行真实的保存和回读动作。
    await acmCheck('E01', 'visible', () {
      expect(find.text('保存成功'), findsOneWidget, reason: '保存后应出现成功提示');
    });
    await acmCheck('E02', 'stored', () {
      expect(find.text('设置甲'), findsOneWidget, reason: '再次打开时应保留设置甲');
    });
  }, tags: ['acm-case-TC-RCP-0001']);
}
```

## 标记与证据

- 直接在 `main` 中注册 `testWidgets`。名称首个词为目标平台内唯一且稳定的运行 ID。每条测试用一个字面量 `acm-case-<case_id>`，按模块和用例 ID 关联。动态注册、分组、变体或间接包装不能视作已扫描。需要跳过时使用字面量 `skip`。
- V4 用 `acm-cases-path` 指向同一提交下的 `module.json`，从实际单条 JSON 读取完整编号和 `functional_point_id`。`TC-RCP-0001` 与 `TC-RCP-10000` 都是模块流水号。功能点移动不换标签。`E01`、`E02` 分别对应 `steps[0].expected`、`steps[1].expected`，同一步多行预期不拆号。
- 旧 V4 和 V3 原标签如 `acm-case-TC-FP001-001` 仍指向原提交和模块。禁止跨模块套用同号，禁止凭数字后缀推导新 ID。明确授权迁移时，按可信 `case-id-map/1` 的项目、模块、原路径、旧编号及两端内容逐项复核，再更新当前源码字面量。未验证的对应标待核对。原运行 ID、历史标签、旧报告和旧快照保留。
- V3 JSON 保持 `1. 保存成功`、`2. 再次打开时保留设置甲` 等原有连续编号。`E01`、`E02`、`E100` 对应第 1、2、100 条预期。调序和增删必须按新语义重核序号。旧文件已有显式 `[E01]` 时按原 ID 兼容，新生成的用例不添加此标记或映射字段。
- 复用执行器提供的 `acm_assertions.dart`。在测试回调内直接 `await acmCheck`，前两个参数均为字符串字面量。一个预期可有多个独立检查，断言 ID 在同一预期内唯一。同一检查的语义未变时保留断言 ID。每个关键 `expect` 提供可定位的中文 `reason`，失败原样抛出。仅有用例标签时不能声称逐项覆盖。
- 用执行器 `scan` 复核实际入口及标记。运行时按原生事件报告通过、失败或未执行。未确认版本的普通编号、执行依据变化时仍可执行，覆盖待核对。历史证据保留原始解释。清单只能由扫描结果导出，禁止手工或由 Agent 另写对应表。
