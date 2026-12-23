# 局部更新与差异检查

先确认允许修改的用例及字段。在隔离目录保留原模块快照和候选副本。标题、优先级或预期措辞只核对相关规范和依据。判据变化时检查相应动作、追溯和同一功能点的风险。

## V4 按 ID 修改

```sh
python3 scripts/generate_cases.py --root "$CANDIDATE_ROOT" --project "$PROJECT" --module "$MODULE" --put "$UPDATED_CASE" --dry-run
python3 scripts/generate_cases.py --root "$CANDIDATE_ROOT" --project "$PROJECT" --module "$MODULE" --put "$UPDATED_CASE"
python3 scripts/check_case_update.py "$BEFORE" "$AFTER" --allow-id TC-REC-0003 --allow-field steps --json
```

- `--put` 提供完整对象，保留未涉及的可选字段和原编号。既有 ID 定位更新，缺少 ID 时，只有标准字段与唯一原件完全一致才复用该 ID，否则追加新编号。有多个相同原件时先指定 ID。修改已有用例须提供其 ID。预期嵌入 `steps`，限定此字段后仍需逐项比对具体步号和动作。默认不改变功能点编号。保留既有扩展，步骤含扩展且需增删时先核对扩展归属。
- `--point FP-001=查看记录` 新建或改名功能点。`--delete TC-REC-0003` 只用于明确删除，未提供的用例原样保留。编号留存在总结中，模块流水高位不回退。`--history` 可重复提供同项目同码的模块快照，旧 V4 可提供原同模块 V3 文件或旧 V4 快照。没有完整历史时说明无法核实更早的占号。
- 经明确授权可传 `--move TC-REC-0003=FP-002`，目标点需要名称时加 `--point FP-002=删除记录`。明确取消分类时传 `--unclassify TC-REC-0003`，可重复指定不同用例。脚本将文件移至 `cases/` 根目录，去除功能点字段。仅在更新输入中漏填分类不会触发移动。用例 ID 和文件名不变，检查新目录、功能点字段、总结链接与追溯。并行新增用[项目校验](module-numbers.md)核对是否撞号。
- 对照计划的写入、改名和删除，与实际的新增、修改、移动、删除、模块引用及总结差异逐项核实。只改一条预期时其他九条、入口和统计应不变。原有 10 条且无历史占号时，再新增两个场景应为 0011、0012，总结同步更新。使用已确定的 ID 重跑，检查无多余写入。
- `--allow-id` 和 `--allow-field` 可重复，未传的维度不限制。仅授权改字段时禁止新增、删除或移动。跨模块目录引用仓库内材料时，分别指定 `--before-root` 和 `--after-root`。脚本会核对已有自动统计区块，`--summary` 可指定关联总结。自定义正文要人工核实。

## 旧格式

V3 局部更新保留原格式和历史字段。例如 `python3 scripts/check_case_update.py 原文件.json 候选.json --allow-id TC-FP001-001 --allow-field expected`。默认 V3 总结传 `--summary` 检查章节、计数与追溯。跨格式改用[独立预检](migration.md)。

退出码 0 表示所查项目通过，1 表示差异需核对，2 表示输入或校验失败。检查警告和真实语义，按允许范围只应用必要文件，保留原有无关改动。
