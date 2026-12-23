# 用例仓库接入与差异核对

只有用户要求接入或操作 Git 时读取。普通生成、增量更新、评审、导出和试转换都只处理本地材料。暂存、提交、推送分别遵循用户授权。涉及真实仓库先说明范围和影响，得到确认再操作。应用代码与用例内容分仓管理。

## 确认输入

1. 核实仓库、远端、输入分支和来源提交。用 `git status --short --untracked-files=all`、`git diff --cached --name-status`、`git rev-parse HEAD` 记录原有改动和基线。工作区与基线不同要单独记录。只在用户明确要求读评论时使用[反馈说明](review-feedback.md)。
2. 用 `python3 scripts/check_project.py --scan --root "$REPO"` 只读列出模块入口、编号、适用端、用例数和材料。可加 `--project "$PROJECT" --module "$MODULE" --platform desktop` 按名称和适用端过滤。扫描支持根目录直接包含项目，或先经过 `test_cases/`、`4-test_cases/` 等一级目录。找到唯一入口后核对 `module.json` 和 `cases/`。检查 `errors` 和退出码，不能将输入错误当成零条用例。
3. 用 `python3 scripts/test_case_contract.py "$ENTRY" --root "$REPO" --links --json` 校验完整模块，查看 `materials` 中的需求和总结。按[协议](test_case_schema_v4.md)只解析仓库内唯一目标。缺失的材料列为警告，歧义或越界则停止。网址和文字按原文保留。已有来源和总结应在同一输入提交中可访问。

并行新增用例时，合并前对共同基线、最新主线和候选的项目目录运行[离线并行检查](module-numbers.md)。同号冲突先人工确认归属。登记、预检报告及工作副本放在业务树外。

## 分辨预期差异

用 `generate_cases.py --dry-run` 预览写入、删除和功能点目录更名，保留本次允许的 ID 与文件列表。用[增量检查](incremental-update.md)核对更新前后的内容。改一条预期通常只改一个 JSON。新增、删除或修改追溯、优先级时复核总结。目录更名应保持 ID 集合及未修改的内容一致。

```sh
git status --short --untracked-files=all
git diff --name-status --find-renames
git ls-files --others --exclude-standard
```

未跟踪的新文件不会出现在普通 diff 中。逐个核对新增文件和删除路径，特别留意其他模块、原有暂存改动、临时输出。获得暂存授权后只传确认过的新旧文件路径，不能将无关文件整目录加入。

```sh
git add -A -- "$OLD_PATH" "$NEW_PATH"
git diff --cached --name-status --find-renames=100%
git diff --cached --check
git diff --cached -- "$MODULE_PATH"
```

检查 A、D、M 和 R 涉及的每个路径。相似模板也可能被误判为更名。上面只识别内容完全相同的文件，修改过的更名会显示为删除加新增，按 ID 核实。若暂存区已有无关改动，保留原状，避免扩入本次提交。按授权记录提交 SHA 和推送结果，遇到冲突、拒绝或状态未知先核实，禁止强推覆盖。
