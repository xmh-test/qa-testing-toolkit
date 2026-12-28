# 自动化技能复验

这些都是隔离示例。技能本身只需要 [test-automation](../../plugins/qa-testing-toolkit/skills/test-automation/SKILL.md) 目录。以下命令从插件仓库根目录运行，示例工程和报告在临时目录操作。

## 标准库回归和离线报告

```sh
python3 -B -m unittest discover -s tests -p 'test_*.py'
SKILL_DIR="$PWD/plugins/qa-testing-toolkit/skills/test-automation"
TRIAL="$(mktemp -d)"
cp -R "$SKILL_DIR" "$TRIAL/test-automation"
mkdir -p "$TRIAL/reports"
cp -R tests/automation/fixtures "$TRIAL/reports/sample"
(
  cd "$TRIAL" || exit 1
  python3 -B test-automation/scripts/normalize_results.py --input reports/sample/native-index.json --output reports/sample/results.json &&
  python3 -B test-automation/scripts/render_html.py --input reports/sample/results.json --output reports/sample/report.html &&
  python3 -B test-automation/scripts/check_report.py reports/sample/report.html
)
```

直接打开生成的 `report.html`。四条无编号宿主测试均通过，不包含设备结论。另有独立的合成验算和缺件反例。安装了 Node 时，回归会在小型 DOM 替身里运行离线筛选脚本。结果不能替代浏览器验证。

| 场景 | 如何复核 |
| --- | --- |
| A01、A02 | 只拷贝技能到临时目录。检查原始输入字节不变，生成、校验独立完成。用下节的无编号 Widget 场景精确单选及复跑 |
| A03 | [V4 示例](business/示例/草稿/module.json) 含一条有分类的多行预期和一条无分类的手机专属用例。逐字比较两个入口的标签与适用范围 |
| A04、A05 | `test_automation_skill.py` 用临时 Git 历史试做单条版本比对和授权更新，其他同值标签及注释不变。无版本、脏文件、历史不可达和多声明作为反例。测试中的局部替换只针对给定样例，不提供通用源码改写命令 |
| A06、A07 | 跟踪两个真实入口到 [共享判据](draft/support/scenarios.dart) 和 [页面对象](draft/support/draft_page.dart)。独立审查可在副本中为手机复制场景并仅去掉末次禁用断言。应报第三步漏验，保留原编号。业务规则确实不同才建议拆分 |
| A08、A09 | 七个标签集合核对名称，`smoke` 同时选中两条。宿主验证含正则符号的标题和动态注册，报告回归拒绝重名、错名和缺终态 |
| A10、A11 | [恢复示例](draft/test/recovery_test.dart) 模拟准备失败、局部清理失败和写入已生效但回执超时。[失败探针](draft/probes/evidence_test.dart) 实际产生断言、清理两个独立错误 |
| A12 | `test_automation_reports.py` 用合成的两台同系统设备和桌面项验证三轮。尝试数 5、6、7，最新通过数 4、5、4，完整业务通过数 1、2、1。使用未编号项验证可见范围重算 |
| A13、A14 | 验证跳过、构建阻塞、未实现、空范围、缺项、旧平台历史、清理失败、人工辅助、归属错配、中文路径、篡改和链接越界 |
| A15、A16 | 隔离执行报告命令，检查输入不被改写。静态任务不运行工程。核对唯一入口、交叉引用、模板与框架分工 |

## Flutter 宿主与 Patrol 发现

需要现有 Flutter SDK 和可离线解析 [示例依赖](draft/pubspec.yaml) 的缓存。首轮使用 Flutter 3.47.8、Dart 3.13.7 和 Patrol 4.10.0。脚本先在空目录中复制技能和现有组件，仅依据技能中的无编号 Widget 示例生成测试并单独执行。再复制 [草稿工程](draft) 到临时目录，离线解析、静态分析、运行宿主测试及发现回调，结束后释放副本。工程只提供 Dart 源码与宿主探针，无签名、原生工程或设备配置。

```sh
python3 -B tests/automation/verify_host.py
```

- [单文件示例](../../plugins/qa-testing-toolkit/skills/test-automation/references/frameworks/flutter/framework.md)使用轻量页面对象，[现有工程](draft/test/empty_test.dart)复用共用对象。分别单选两次，每次恰好一条。在单文件示例的临时副本中让空名称也能保存，必须由保存按钮的业务断言捕获。
- [页面对象与场景示例](../../plugins/qa-testing-toolkit/skills/test-automation/references/frameworks/flutter/page-object.md)与工程实现逐段核对。三个共享场景逐一单选，再以两个种子乱序运行。
- 取证探针包含一条通过、一条跳过和一条双错误。共享场景的负对照只改临时副本，让清空名称后的保存按钮错误地保持可用，必须捕捉到对应中文断言。
- `probes/discovery_test.dart` 调用同一 Patrol 入口并启用当前依赖的发现模式。实际用宿主标签过滤器对照七个非空子集。发现使用空回调，只证明当前注册与筛选。没有验证 Patrol CLI 转发、移动应用启动、权限交互或桌面应用。

## 原生取证

[证据目录](fixtures) 的 `empty.jsonl`、`host.jsonl` 和 `evidence.jsonl` 分别来自宿主 `flutter test --machine --no-pub` 执行单条、三个共享场景和失败探针。移除绝对路径前缀、替换进程号，保留原有事件结构、结果、原始错误和终态。`native-index.json` 由本次选择整理，只用于复验前两批，时间为样例批次标签。

`host-native.json` 和 `diagnostic.json` 来自 [本地 Swift 包](host/Package.swift) 的真实 macOS XCTest，使用 Xcode 27.2 导出，设备标识和名称已替换，源位置改为相对路径。首批通过一条、跳过两条。诊断批通过、跳过和故意失败各一条。它们只验证该导出格式，不证明移动端结果格式。以下命令需要本地 Xcode，目标架构按实际宿主选择，第二次命令应报告示例失败。

```sh
OUT="$(mktemp -d)"
cp -R tests/automation/host "$OUT/host"
(
  cd "$OUT/host" || exit 1
  xcodebuild test -scheme DraftHost -destination 'platform=macOS,arch=arm64' -derivedDataPath "$OUT/build" -resultBundlePath "$OUT/host.xcresult" -disableAutomaticPackageResolution -skipPackageUpdates CODE_SIGNING_ALLOWED=NO
  xcrun xcresulttool get test-results tests --path "$OUT/host.xcresult" > "$OUT/host-native.json"
  TEST_RUNNER_EXAMPLE_DIAGNOSTIC=1 xcodebuild test -scheme DraftHost -destination 'platform=macOS,arch=arm64' -derivedDataPath "$OUT/build" -resultBundlePath "$OUT/diagnostic.xcresult" -disableAutomaticPackageResolution -skipPackageUpdates CODE_SIGNING_ALLOWED=NO
  xcrun xcresulttool get test-results tests --path "$OUT/diagnostic.xcresult" > "$OUT/diagnostic.json"
)
```

新采集材料保留在临时目录。先核实身份、错误与选择，再对副本脱敏。不要直接提交原始附件或临时工程。
