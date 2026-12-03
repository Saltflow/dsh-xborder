# 两处呈现调整验收｜2026-12-03

工作目录为 monorepo `packages/xborder`，起点 `8ffbb603eeebbb592c5882e079a1cabcf984f34d`。仅修改结论行模型标签和 A02 股数提示的呈现；未 commit，原有根目录 `.acl-reports/` 未动。

- 结论使用“模型：保险集团ROE/分红代理（代理，非专用）”及“模型：银行业务驱动（代理，非专用）”。模型名只出现一次，代理性质仍明确可见。
- 招商 A02 正文为“股数采用披露值 25.22bn（2026-09-30）；推算值偏差 16.2% 已忽略”。人保没有降级校验偏差，正文仍说明“未核实至报价日”。
- JSON `caveats[A02].source_detail` 保留原始证据，并增加 `display_text`，保存完整来源、URL、原始字段、日期、未核实范围及影响口径。报告与面板直接渲染同一 `user_text` / `source_detail.display_text`，明细默认折叠；原始数字未舍入。

## 数值与静默兜底检查

沿用上一批审计缓存，在修改前后分别离线重建 21 份报告，逐路径比较数字。[数值收据](../.tmp/presentation-20261203/numeric_receipt.json)共核对 **116,366** 个原有数值路径；除缓存年龄和同行发现耗时外，改变、删除、新增均为 **0**。`valuations`、`sensitivity`、`central`、`cross_check` 全对象相等；charts 除源码指纹 `result_id` 外相等。前后 JSON、Markdown、SHA-256 和回放脚本均在同目录。

两个指定面板沿用原始冻结输入，仅更新提示和结论的呈现。[面板数值收据](../.tmp/presentation-20261203/panel_numeric_receipt.json)另核对 **9,276** 个数字路径，全部相同且无计时豁免；估值、敏感性、中枢价、交叉估值、charts 和 workbench 全对象相等。

静默兜底检查：没有更改取数、选择分母、阈值、期间、模型或计算。缺失权威股数及直接披露冲突仍停价，不保留旧正常价格；正常披露、推算偏差、不可替代拒绝与 JSON/报告/面板一致性均有回归覆盖。提示保留具体采用动作、日期和被忽略的偏差，完整来源及“未核实至报价日”在用户可展开的明细中可见。未触及的存量链路不在本次兜底审计范围。

## 验证结果与边界

- 全量 Python：**1,223 passed**，60 个既有警告；使用 `.venv/Scripts/python.exe -X utf8 -m pytest --basetemp=.tmp/presentation-20261203/pytest -o addopts= -q`。[日志](../.tmp/presentation-20261203/pytest.log)
- 全量 Node：**103 passed**，0 failed；`XBORDER_TEST_PYTHON` 指向本包环境。[日志](../.tmp/presentation-20261203/node.log)
- `npm run check` 与 `npm run pack:check` 均退出 0。真实 npm 包逐文件与当前工作区字节比较通过；包名、private、分发列表不变，未发布。[包收据](../.tmp/presentation-20261203/package-receipt.json)
- 标准 `npm test` 原始运行仍因既有 `.tmp/pytest` 的 WinError 5 产生 **1,073 passed / 150 setup errors**。没有删除该目录或改动测试运行器；上述独立完整套件使用新目录全部通过。不能把标准命令本身记为通过。[原始失败日志](../.tmp/presentation-20261203/npm-test.log)
- 两个面板已重生成：[人保](../.tmp/panel-601319.html)、[招商](../.tmp/panel-600036.html)。Edge headless 在 1440/800 宽度检查折叠和展开，文档无水平溢出、无 JS 异常；800 宽度截图人工查看，A02 正文为一行。[浏览器记录](../.tmp/presentation-20261203/browser.log)
- 静态面板继续采用原有 Page 组件及 Markdown 结论渲染器；结论提升到顶部是既有静态导出行为，没有更改实时 Verdict。没有重新核实外部资料，也未部署或完成实时交互验收。

交付改动共 8 个源码/测试/文档文件，新增 87 行、删除 7 行，增删合计 94 行；恢复旧代码 0 行。`.tmp` 验收脚本与生成证据不纳入分发。
