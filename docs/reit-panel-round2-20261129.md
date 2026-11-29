# REIT 图表与可读性验收

本轮只修改 `client.js`、前端测试及本文档。计算公式、门槛、取数与 Host 数据映射未改；没有提交或发布。

## 展示

- 期限 × 实际门槛分组柱图，现价用虚线表示；基准口径只有在引擎标明项目加权时才称项目加权。
- 残值 0/50/100% 分别展示生命周期 IRR 折线与买入门槛对应价柱图；默认买入门槛 7%，自定义时同步读取结果配置。
- 最近四个已披露完整单季的每份可供分配柱图，同时展示期间和披露日。沿用原表格的每份换算，不另行外推。
- 生命周期、五年退出各一张年度现金流堆叠图，直接展示 Host 已汇总的分派和退出回款。
- 各图具有标题、单位、数据点 title 和空数据说明；缺失点不补零，折线不跨越缺失点。保留明细表便于核对和打印。
- 复用股票图表配色、字体、边框和主题变量，增加斜线、圆点、十字纹理及黑白打印样式。
- 顶部先展示价格门槛结论；不可估值时突出拒绝原因与已取得资料数量，隐藏空 KPI。
- 窄屏表格可横向滚动并可键盘聚焦，首列不折行；数字右对齐、百分比两位、金额千分位。

## 验收材料与复现

- `.tmp/reit-panel-508091.html`：本轮首次由测试 DOM 渲染器使用 `.tmp/probe-508091.json`（时点 2026-11-28）生成；后续已由当前 CLI 同源结果刷新，最新数值与复现命令见 [可读性收尾](reit-panel-readability-20261129.md)。没有重新联网取数；页面注明静态只读，禁用编辑按钮。
- PowerShell：`$env:XBORDER_REIT_PREVIEW_BUNDLE='.tmp/probe-508091.json'; node --test tests/workbench.test.mjs`。未设置该变量时生成明确标注合成数据的 `.tmp/reit-panel-fixture.html`。
- Node：61 passed，覆盖 conditional/unavailable、四类图表有数/无数、场景值与日期、堆叠值、缺失/零/负值、自定义门槛及窄屏表格标记。
- `npm run check`、`npm run pack:check` 通过；XBorder 打包文件数仍为 89，清单不含 `.tmp`。
- `npm test` 使用原始 `.tmp/pytest` 命令：859 passed、68 setup errors，均为既有目录的 `PermissionError: [WinError 5]`；未改权限、未换临时目录。日志 `.tmp/reit-charts-npm-test.log`。Node 已独立运行。
- `git diff --check` 通过。

## 验证边界

SVG/DOM 与样式检查不等于 DSH 运行时视觉验收。无头 Edge 启动遇到 GPU 错误；计算机使用工具返回未获准使用 Microsoft Edge，未继续操作浏览器。桌面、窄屏、暗色及纸面实际观感仍需打开快照复核。
