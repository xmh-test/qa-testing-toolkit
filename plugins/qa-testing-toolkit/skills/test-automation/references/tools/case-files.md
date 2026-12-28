# 读取用例文件与核对版本

## V4 目录

从选定版本的项目和模块进入 `module.json`，读取顶层 `module_code` 与 `last_case_no`。只在本模块 `cases/` 递归枚举单条 JSON 一次，不跟随符号链接。直接存放的无分类用例省略功能点字段，有分类的核对首层目录编号与 `functional_point_id`。不依据总结推算条目。

文件名须逐字等于 `case_id` 加 `.json`，核对前缀、高位、项目内重号和路径冲突。冲突的各来源全部列出并停止关联，继续处理可确认项，不从路径猜编号。

- `title` 帮助理解，`platforms` 决定适用范围，`precondition` 逐项准备。依次读取 `steps[].action` 与同一对象的 `expected`，一条多行预期中的必要条件逐项核实。
- `cleanup`、`destructive` 决定恢复及授权需求。未声明仍清理本次新增的临时资源。`backend_required` 只表示测试后端时是否执行，缺省为未知。优先级、标签、功能点和需求引用按需保留，业务标签无需全量转成原生标签。

## 业务标签

编号标签使用 `case-id-<完整编号>`，可选版本标签使用 `case-commit-<完整提交号>`。按原样保留编号和前导零。无编号时省略两者。具体注册方式见相应语言指南，已有实现无法可靠表达单条归属时说明限制，不从分组标签推断。

## 只读核对单条文件的 Git 版本

仅在[业务版本规则](../common/business-cases.md)适用时使用。进入业务文件所属仓库根目录，`CASE_FILE` 为仓库内单条用例的相对路径，`CASE_REV` 为已确认的目标修订。逐步查看输出，遇到错误、未提交的依据、浅历史或无法跟踪的路径变更时停止认定版本。读取本地历史无需切换分支。

```sh
git status --porcelain -- "$CASE_FILE"
git rev-parse --is-shallow-repository
git log -1 --format=%H "$CASE_REV" -- "$CASE_FILE"
```

将最后一条命令返回的完整 40 或 64 位十六进制提交号记为 `LAST_CHANGE`。输出为空或格式不符时不继续。用下列命令对照选定版本原件、开发依据和编号，确认内容一致。仓库中其他文件的提交不推进本条版本。

```sh
git show "$CASE_REV:$CASE_FILE"
git show "$LAST_CHANGE:$CASE_FILE"
```

仅核实版本不会修改测试。使用 Dart 注册标签时见[注册与筛选](../frameworks/dart/registration.md)。
