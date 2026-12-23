# V4 模块编码、占号与离线换号

从生成技能目录运行。字段定义见 [V4 协议](test_case_schema_v4.md)。普通生成和增量更新只读写本地文件。Git 操作与[读取评论](review-feedback.md)各自按需启用。

## 新模块与已有模块

1. 将 `ROOT` 指向项目的父目录。先用 `--dry-run` 查看计划和建议编码。已确认英文缩写时显式传 `--module-code REC`。未指定时从英文首字母或名称生成候选，缺少可用英文时给出可复现的字母组合。保留已协商的编码，冲突先核对归属。
2. 新条目按输入顺序共用模块流水。省略 `case_id` 即自动追加，明确写入新号时只能写下一号。已有 ID 只用于更新对应原件，缺 ID 的完整标准内容只在唯一匹配时认作重放。标题相同不足以定位用例。修改原件随附 ID。
3. 有分类、无分类用例共用同一高位。旧 V4 无模块码时无分类新增请显式给出 ID，不通过伪功能点分号。增量写入使用入口高位。`--history` 可重复提供同项目同码模块快照，`--project-history` 提供项目快照。`--registry` 接受另存的登记文件。历史高位高于当前时继续在高位之后分配。删除不降低高位，不自动清空整个模块。旧 V4 与 V3 保留原规则。
4. 例行维护见[增量检查](incremental-update.md)。不得通过修改编码或重排流水来消除冲突。单独核对授权的模块改名，保留原编码。新模块不得占用已退役编码。

可选登记文件由项目负责人提供并保存在业务树外。以下合成示例登记一个模块及退役编码。每份文件仅适用于指定仓库、输入分支和项目。本轮离线登记与换号限定 `main`。

```json
{
  "input_branch": "main",
  "project": "示例项目",
  "reserved_codes": ["OLD"],
  "modules": {"记录": {"module_code": "REC", "last_case_no": 12}}
}
```

## 项目与并行分配检查

```sh
python3 scripts/check_project.py --project "$PROJECT_DIR"
python3 scripts/check_project.py --project "$PROJECT_DIR" --registry "$REGISTRY" --history "$EARLIER_PROJECT"
python3 scripts/check_project.py --project "$RENAMED_PROJECT" --history "$EARLIER_PROJECT" --rename 记录=记录管理
python3 scripts/check_project.py --base "$COMMON_PROJECT" --main "$LATEST_PROJECT" --project "$CANDIDATE_PROJECT"
```

- 参数均为隔离快照中**同名项目目录**，不填模块目录或 Git 引用。`--history` 和 `--rename` 可重复。登记只证明归属及高位。检测具体已删除编号需要删除后的快照。没有凭据时只报告已检查的范围，不宣称排除全部历史占用。
- 分支各自分号。并行检查的三个输入依次是共同基线、最新主线和独立候选。两边同时增加同号、同码或同时越过同一高位后又删除时退出 1。基于最新主线重新为尚未发布的新增用例分号，核对引用，更新共同基线后复查。检查通过退出 0。此命令只读本地目录，不调用流水线。

## 旧 V4 显式换号

仅对用户指定的旧模块执行。`CODES` 是 UTF-8 JSON 文件，例如 `{"文件管理":"FILE","收藏管理":"FAV"}`。`REPO` 为冻结的仓库根目录，`PROJECT_DIR` 为其中的项目目录，可保留 `test_cases/` 或数字前缀。`SOURCE_SHA` 是完整 40 位小写提交号。`OUT` 是源根目录以外、父目录已存在的全新隔离目录。

```sh
python3 scripts/renumber_cases.py --root "$REPO" --project "$PROJECT_DIR" \
  --input-branch main --source-commit "$SOURCE_SHA" --codes "$CODES"
python3 scripts/renumber_cases.py --root "$REPO" --project "$PROJECT_DIR" \
  --input-branch main --source-commit "$SOURCE_SHA" --codes "$CODES" --output "$OUT"
```

- 默认在临时副本试转换并回读。两次可附加相同的 `--history` 项目目录或 `--registry` 文件。Git 输入核对本地 main 和项目所有文件。无 Git 元数据的导出快照会发出警告，须在受信任仓库独立核实。冻结输入不变，换新输出目录重跑。已换号、缺模块、材料不一致、链接越界、重号或目标已存在时停止。
- `tree/` 内保留完整项目相对路径和材料。每个选中模块按实际功能点、旧 ID 的自然顺序从 1 分号。无分类用例放最后，按旧 ID 自然排序，换号后仍直接位于 `cases/` 下。入口仅增加编码和高位，单条 JSON 只改顶层 `case_id` 与文件名。若输入还带独立旧编号字段，纯换号会停止并定位到用例，避免丢失凭据或把双编号带入正式用例。总结更新自动统计、明确的编号及相对链接。项目中同号的其他模块用 `模块名/旧编号` 或完整链接定位。固定历史链接、来源文字和历史编号列保留，手写统计及非总结附件另行核对。
- `report.json` 列出模块、变更路径、警告、保留证据 `preserved` 和需人工定位的 `unresolved`。`ready` 只表示机械转换通过，需逐项核实未解决引用。
- `case-id-map.json` 独立于业务树。`schema_version` 为 `case-id-map/1`，含 `input_branch`、`source_commit`、`project` 和 `modules`。每组含 `module`、`module_code`、`entries`。条目含 `old_id`、`new_id`、从仓库根起算的 POSIX 路径 `old_path`、`new_path` 及 `content_sha256`。每模块一对一完整覆盖，项目内新编号唯一。
- 内容摘要取原始对象，仅移除顶层 `case_id`，用 `json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)` 序列化后对 UTF-8 字节计算 SHA-256。保留扩展、文案和数组顺序。平台须另行指定受信任目标提交，独立核对源与目标。禁止按仓库内任意同名文件自动继承评审。V3 转换会改变结构，使用[单独流程](migration.md)。

## 合成联调

从插件仓库根目录运行，`D` 指向不存在的新目录，所有提交仅位于临时合成仓库。`review.json` 为独立反馈样本，包含早于冻结输入的目标修订。

```sh
python3 -B tests/serial_example.py "$D"
P=plugins/qa-testing-toolkit/skills/test-case-generator/scripts
python3 -B "$P/renumber_cases.py" --root "$D/source" --project "$D/source/示例项目" \
  --codes "$D/codes.json" --input-branch main --source-commit "$(git -C "$D/source" rev-parse refs/heads/main)" \
  --output "$D/bundle"
python3 -B "$P/check_project.py" --project "$D/bundle/tree/示例项目"
python3 -B -m unittest discover -s tests -p 'test_case_numbers.py'
```

合成输入共 5 条。文件管理中 `FP-2` 排在 `FP-10` 前，`TC-OLD-2` 排在 `TC-OLD-10` 前。共享旧号 `TC-FP001-001` 在文件管理对应 `TC-FILE-0003`，在收藏管理对应 `TC-FAV-0001`。原通过结论及评论仅来自文件管理。文件管理的 `TC-OLD-1` 对应 `TC-FILE-0004`，保留待评审。
