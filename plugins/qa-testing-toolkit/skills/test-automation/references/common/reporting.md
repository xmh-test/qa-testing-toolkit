# 离线报告与证据

按任务选用。已有可靠的原生报告就核验选择、结果和附件，保留原件。调试可只给结论和证据位置。正式验收缺少可读报告时使用本目录配套脚本。报告任务只读已获准的材料，不启动应用、设备、网络或测试。

## 先核对口径

- 按来源与完整编号区分业务用例，来源包含项目及模块。无编号测试按原生项单列。同一依据可覆盖多项实现。不同业务版本分轮比较。
- 原生项按工程、框架、入口、完整原生名、变体和实际目标区分。同系统两台手机保留两个目标，系统名、展示名和标题均不能替代实际身份。宿主不冒充桌面应用或手机。仅记录选定的组合。
- 每次尝试独立留存，原生证据不复用。按同项序号取最新一次，失败后复跑通过显示“复跑通过”。新一次受阻或中断不能沿用旧成功。记录每次使用的应用源码状态和工具，技术复现保留待核实限制。
- 分开统计业务完整通过、无编号通过、待验项、累计尝试、测试体实际启动和最新原生状态。筛选仅重算可见项，页首结论固定为全范围。一个业务编号必须所有选中的必要实现与目标都达标才完整通过。

| 原生状态 | 依据 |
| --- | --- |
| passed / failed | 真实单条原生终态。分别保留原始错误、失败阶段和人工判断 |
| skipped | 明确跳过，测试体未启动 |
| blocked | 启动前或过程中受阻。构建失败按批次说明并指明受阻项，不能伪造断言 |
| interrupted | 终态缺失或不可信，保留最后可靠阶段和已知启动事实 |
| not_run / not_implemented | 尚未尝试 / 没有实现，保留待验缺口，无尝试 |
| unknown / not_applicable | 范围待核实 / 有依据不适用。前者不能通过，后者排除出待验和通过数 |

登记、发现、批次成功字样或返回码不能当作单条执行。`started` 仅在确认进入测试体时为 `true`，明确未进入用 `false`，不明用 `null`。全范围通过要求待验非空，所有必要项最新原生通过，可归属的证据完整，清理已完成或明确无需清理，且无人工补做、业务疑问或未决范围差异。清理失败单列，不篡改原生通过。选填截图缺失需说明，不否定原生结果。

## 从本轮材料生成

工程根目录下使用排除出源码提交的 `reports/<新轮次>/`，仅创建实际有内容的 `native/`、`logs/`、`screenshots/`、`videos/`、`artifacts/`。保留受控原件，报告目录仅放已审查的脱敏副本。记录采集缺口、裁剪和替代标识，不编造附件。三条命令只用 Python 3.9+ 标准库。`SKILL_DIR` 指本技能目录，`RUN_DIR` 指本轮目录。

```sh
python3 "$SKILL_DIR/scripts/normalize_results.py" --input "$RUN_DIR/native-index.json" --output "$RUN_DIR/results.json"
python3 "$SKILL_DIR/scripts/render_html.py" --input "$RUN_DIR/results.json" --output "$RUN_DIR/report.html"
python3 "$SKILL_DIR/scripts/check_report.py" "$RUN_DIR/report.html"
```

仅转换时需要第一步。从实际选例和命令记录自动整理临时索引，不让测试作者再维护一份用例。已有等价摘要直接运行后两步。输出和输入在同一目录，输出只建新文件。复跑另存新的原生文件并追加尝试，用新文件名重新汇总。保留失败的原记录。

下面是项目已有结构化结果的最小输入示例。用于演示转换，不能代替项目证据。实际使用填写真实时间、工程、源码状态和工具版本。

`native-index.json`

```json
{
  "run": {"id":"草稿","scope":"宿主单项","time":"示例首轮","source":"示例工作副本，有修改","tools":"示例工具 1"},
  "items": [{"project":"editor","framework":"unit","target":"host","entry":"draft","name":"空名禁用保存"}],
  "batches": [{
    "project":"editor","framework":"unit","target":"host","time":"示例首次",
    "format":"structured","path":"native/首轮.json",
    "selected":[{"index":0,"seq":1,"cleanup":"not_required"}]
  }]
}
```

`native/首轮.json`

```json
{
  "project":"editor","framework":"unit","target":"host",
  "results":[{"entry":"draft","name":"空名禁用保存","started":true,"status":"passed"}]
}
```

## 临时索引字段

- `run` 必填项见上。`source` 记录应用版本及工作区差异。业务信息另列在可省略的 `cases` 数组，每条有 `case_id`、`title` 和 `source`，可加 `module`、`commit`（已核实的完整提交号）、`steps` 和 `expected`。身份不明不强行关联。
- `items` 提供上述原生身份，变体 `variant` 可省，`device` 为展示名，`module` 为筛选模块。`case` 是 `cases` 的从零开始的索引，不关联时省略。`availability` 默认 `not_run`，还可取 `not_implemented`、`not_applicable` 或 `unknown`。后两种注明 `reason`，缺实现可用业务标题描述并省略入口。待核实的业务、项、尝试或整轮标注 `pending: true`，不能据此宣布验收通过。
- `batches` 每批限定一个工程、框架、目标和时间。`selected` 来自本次选择，`index` 指向 `items` 的零起索引，`seq` 从 1 连续递增。同入口完整名不可区分时停止归属。数据变体使用可区分的完整名，或分批保存唯一命中的证明。
- 每次尝试注明 `cleanup`，取 `done`、`not_required`、`failed` 或 `unknown`。`mode` 为 `automated`、`host_assisted` 或 `manual_assisted`，人工辅助须有 `manual_steps`。可附 `phase`、`description`、`expected`、`actual`、`category`、`explanation_source`。若源码或工具已变，补本次 `source`、`tools`。独立确认启动事实后可补 `started`，不得与证据冲突。
- 每条原始附件路径只登记一次，多个尝试可引用同一附件。`artifacts` 按文件列出 `kind`（`log`、`screenshot`、`video`、`attachment`）和 `path`，必要附件注明 `required: true`。选择项的 `artifacts` 数组引用文件相对路径，共享日志可被多次引用。不能定位到单项的只放本轮附件。原生文件随批次自动登记。
- `issues` 每条含 `target`、`location`、`action`、`expected`、`actual`、`count`（复现次数）、`category`（未知填“待定位”）、`evidence`（已登记的文件路径数组）。保留原生错误，判断另写。`diagnostics` 可追加未解决差异。

## 清理、人工参与与复跑

- 合并原生结果、批次和单项说明时保留各自明确的限制。任一处标明 `pending` 就列为待核实。`manual_steps` 有内容时按人工辅助处理，即使漏填 `mode`。普通自动测试不需要人工字段。
- 清理信息有冲突时保留各来源的值。任一处报告失败即记失败，其余冲突记待核实。之前某次清理失败或未确认时，后来重试成功或无需清理都不能证明已恢复。已经完成清理的正常失败可按最新复跑结果验收。
- 核对原资源的归属和终态，确认没有残留后，将单独的恢复记录登记为附件。在原尝试的 `selected` 对象中补充 `recovery`，例如 `{"time":"复核时间","description":"按原对象编号回读，确认已释放","evidence":"logs/恢复核验.txt"}`。保留该次原始 `cleanup` 和错误，用新文件名重新转换。每次待核实的尝试都要能追溯到对应记录。
- 核验时间、说明和附件引用缺一不可。附件须可读且摘要一致，缺失或变化时仍待处理。工具只能校验引用与文件，现场是否恢复须由实测者确认。

## 原生输入与核查

- `format: structured` 仅接收可信的项目结构化证据，`results` 每条提供入口、完整名、启动事实、状态及必要的 `error`。有变体时一并给出。不要由退出码、自然语言或未执行的发现回调构造结果。
- `format: flutter` 读[单批机器事件](../frameworks/flutter/integration-test.md)。`format: xctest` 读[单设备原生导出](../frameworks/patrol/framework.md)。仅录入实际运行材料。发现批次标 `discovery: true` 会被拒绝。
- 未核实的原生格式、设备、内置重试或重名无法分辨时保留原件，说明限制。
- `format: blocked` 专用于启动前受阻，填 `reason`，无需原生文件。启动后受阻按实际结构化事实记录。
- `schema_version: 2` 摘要由工具生成本地键，将选择索引替换为业务与测试项引用，保存 `attempts`、证据摘要与归属。渲染和检查都会按业务来源与完整编号重新核对归属键。不要手改摘要来转移执行结果，归属有误时回到原选择与证据重新核验。早期版本 2 摘要若缺少原生文件的批次核验记录，仍可展示结果，但无法证明转换时没有丢失错误或清理冲突。使用原始索引和证据重新转换后再验收。无原生证据仍能展示已知事实，不能完整通过。版本 1 原始 JSON 只读展示，按原编号和原平台保留顺序，缺失内容显示“历史未记录”。要核对旧 HTML 时从原 JSON 生成新文件。
- 所有文件以报告目录为界，使用原始相对文件名（含中文和空格），不接受编码路径、上级路径或符号链接。附件和文本先人工脱敏，`redact` 可补充待遮盖的字面值数组，只用于摘要。索引、原始错误、日志、图片和录屏另行检查，不能仅依赖自动遮盖。
- 单条原生终态和批次验收分别保留。原生错误与通过终态矛盾、批次状态未知或无法归属的容器失败都阻止整轮通过。
- 检查器重算结构、归属与统计，检查链接、文件与摘要。截图检查 PNG 数据块、校验码和结束块，或 JPEG 帧、扫描及结束标记，不解码全部像素。选填截图异常同样报告文件问题，但不阻止其他条件完整的验收。缺失附件可在报告中定位，修复后重新生成。失败测试可以得到结构完整的报告。检查通过也不能确认证据来源真实、业务判据充分或数据已恢复。
