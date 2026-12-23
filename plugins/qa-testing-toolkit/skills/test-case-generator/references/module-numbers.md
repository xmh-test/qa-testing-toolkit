# V4 模块编码与流水分配

从生成技能目录运行。字段定义见 [V4 协议](test_case_schema_v4.md)。普通生成和增量更新只读写本地文件。Git 操作与[读取评论](review-feedback.md)各自按需启用。

## 新模块与已有模块

1. 将 `ROOT` 指向项目的父目录。先用 `--dry-run` 查看计划和建议编码。已确认英文缩写时显式传 `--module-code REC`。未指定时从英文首字母或名称生成候选，缺少可用英文时给出可复现的字母组合。保留已协商的编码，冲突先核对归属。
2. 新条目按输入顺序共用模块流水。省略 `case_id` 即自动追加，明确写入新号时只能写下一号。已有 ID 只用于更新对应原件，缺 ID 的完整标准内容只在唯一匹配时认作重放。标题相同不足以定位用例。修改原件随附 ID。
3. 有分类、无分类用例共用同一高位。增量写入使用入口高位。`--history` 可重复提供同项目同码模块快照，`--project-history` 提供项目快照。`--registry` 接受另存的登记文件。历史高位高于当前时继续在高位之后分配。删除不降低高位，不自动清空整个模块。
4. 例行维护见[增量检查](incremental-update.md)。不得通过修改编码或重排流水来消除冲突。单独核对授权的模块改名，保留原编码。新模块不得占用已退役编码。

可选登记文件由项目负责人提供并保存在业务树外。以下合成示例登记一个模块及退役编码。每份文件仅适用于指定仓库、输入分支和项目。登记文件的 `input_branch` 限定为 `main`。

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
