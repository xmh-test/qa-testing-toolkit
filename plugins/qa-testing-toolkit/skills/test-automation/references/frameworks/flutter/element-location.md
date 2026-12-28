# Flutter 定位与页面读回

用 `find.byKey`、语义或 `find.descendant` 限定列表行和弹窗，先检查 `findsOneWidget`。延迟构建列表用受限的滚动次数，已构建的目标可用 `ensureVisible`。重新查询当前控件，路由退出先等离场结束。普通动画限制 `pumpAndSettle` 时间，持续动画和后台请求用截止时间与业务条件。为定位增加局部语义 Key 前核对已有 Key、焦点与状态，不批量引入 GlobalKey。

将这些查找和等待封装在[页面或组件对象](page-object.md)内。用例描述用户动作与业务判据，不向场景返回 `Finder` 或控件实例。
