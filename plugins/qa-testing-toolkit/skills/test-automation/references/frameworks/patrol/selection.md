# 同文件精确选择

先看项目锁定的 CLI 帮助和实际入口，以下为[三条注册](framework.md)的示例选择。文件和设备必须同时限定。A、B、C 只表示示例顺序，结果按完整原生身份确认。

```sh
patrol test --target patrol_test/draft_test.dart --device "$MOBILE_ID" --tags 'case-id-TC-DRAFT-0002'
patrol test --target patrol_test/draft_test.dart --device "$MOBILE_ID" --tags 'case-id-TC-DRAFT-0001 || draft_hint'
```

| 范围 | `--tags` 表达式 |
| --- | --- |
| A | `case-id-TC-DRAFT-0001` |
| B | `case-id-TC-DRAFT-0002` |
| C | `draft_hint` |
| A、B | `smoke` |
| A、C | `case-id-TC-DRAFT-0001 \|\| draft_hint` |
| B、C | `case-id-TC-DRAFT-0002 \|\| draft_hint` |
| A、B、C | `smoke \|\| draft_hint` |

按实际发现结果检查表达式的全部命中，包含继承标签、无编号测试及数据变体。`smoke` 同时选中前两条，不能单选。只复跑 C 仍只用 `draft_hint`。普通标签不唯一或输出同名无法归属时先提出补唯一普通标签或拆文件。命令或标签逻辑未经证实不执行更大的范围。
