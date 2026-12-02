# 报告审计第一批修复验收｜2026-12-02

本批仅处理 R01、R02、R04、R06 的解释、展示和假设披露；不修改现金流、税率、估值公式或研究门槛，未 commit。工作目录为 monorepo `packages/xborder`，分支 `main`，起点 `28568a8`。原有未跟踪审计文档、横向报告和根目录 `.acl-reports/` 均保留。

## 修复与验收范围

| 项目 | 触发条件与报告措辞 | 验证 |
| --- | --- | --- |
| R01 | 第 5.1 节按实际 `cash_flow_basis` 和 `terminal_mode` 区分 FCFE/DPS/FCFF；技术周期显示稳态现金，删除并未发生的“净债务不足改用股息”叙述；保留 FCFF 代理及利息/税项未调整限制 | 茅台、天孚原始快照；合成 FCFE/DPS/FCFF 和技术周期测试 |
| R02 | 第 5.1 节并列期末终值、折回今日现值、占总现值比例；使用实际折现期间、当前 hurdle 和财报币每股单位；FCFF 统一除股数，占比的分母为含净现金调整的股权总现值 | 四家指定报告及分数期间测试；数值逐项对共享 trace 核验 |
| R04 | 银行利润桥旁显示“按 25% 税率假设估算”、实际预测期间、影响和研究政策依据；沿用 caveats 到 JSON、报告及面板，回算后同步更新 | 招商、平安；正常、非银行、轨迹缺失、输入拒绝、工作台回放、Node 面板披露测试 |
| R06 | 结论紧邻增加终值占比和模型类型；超过 85% 标“高度依赖终值”；代理标“非专用经营模型” | 人保、五粮液、美的首页；85% 边界和未知占比测试 |

R04 机器字段使用 `caveats[code=R04]`：`original_input=null` 表示未使用公司有效税率证据，`replacement_input=[0.25]` 来自实际逐期轨迹；同时有 `status`、`trigger`、`reason`、`source`、`as_of`、`periods`、`input_path`、`affected`。依据是“XBorder 银行简化代理固定税率政策”，披露版本 v1 / 2026-12-02；原始设定日期明确未知，不把披露日期冒充外部证据日期。原有 traces 中税率保留。

影响入口是报告生成和工作台回算；银行披露覆盖三个情景的预测期、利润还原、额外拨备税后影响、利润、分红、估值。没有新增替代值或放宽计算门槛。原有关键输入缺失时仍拒绝估值并清空价格；终值贡献缺失显示不可核验，不补零；税率轨迹缺失只报告披露不可核验，不生成假税率。

## 数值零变化的证据

使用审计保留缓存，在修改前保存 bundle、完整 JSON 和 Markdown；修改后重新构建 21 份报告。21 份修复前估值还与原审计 JSON 的 `valuations` 全对象完全相等：[核对收据](../../.tmp/report_fix_20261202/audit_valuation_parity.json)。

[逐字段数值收据](../../.tmp/report_fix_20261202/numeric_receipt.json) 检查 **114,471 个原有数值路径**：除缓存年龄及同行发现耗时这两类运行计时元数据外，改变/删除为 **0**。价格、IRR、占比、现金流、敏感性与交叉估值完全不变；`valuations`、`sensitivity`、`central`、`cross_check` 逐对象相等，charts 除内容指纹 `result_id` 外完全相等。新增数字仅是 R04 披露中已有税率 0.25 的副本。源码变更导致工作台版本/结果指纹变化，不是金融数值变化。

| 基准 7% / 财报币每股 | 期末终值 | 今日终值现值 | 占股权总现值 | 期间 |
| --- | ---: | ---: | ---: | ---: |
| 招商银行 | 53.81626394 | 33.51406448 | 73.754664% | 7 |
| 平安银行 | 13.35716521 | 8.31817119 | 71.721043% | 7 |
| 贵州茅台 | 784.23957264 | 488.38499144 | 62.274974% | 7 |
| 天孚通信 | 240.22658075 | 122.11901228 | 73.475421% | 10 |

前三家直接对应 `workbench.traces.base.terminal_pv["0.07"]`。天孚原 JSON 没有工作台 traces，本批未擅增工作台结构；以同一个 `workbench.trace()` 计算核对，结果与报告一致。人保首页为 **93.94%**，五粮液 **85.29%**，美的 **74.93%**，三个均标注代理，前两个标高度依赖终值。

## 报告前后对照

[人保、招商首页与完整第 5 节原文对照](../../.tmp/report_fix_20261202/comparison.md)。完整报告：[人保修复前](../../.tmp/report_fix_20261202/601319_SS.before.md)、[人保修复后](../../.tmp/report_fix_20261202/601319_SS.after.md)、[招商修复前](../../.tmp/report_fix_20261202/600036_SS.before.md)、[招商修复后](../../.tmp/report_fix_20261202/600036_SS.after.md)。同目录保留全部 21 份 before/after JSON、Markdown、基线脚本和核验脚本；缓存与生成数据未加入提交。

## 检查与限制

- 完整 pytest：**1205 passed**，60 个既有警告。命令 `.venv/Scripts/python.exe -X utf8 -m pytest --basetemp=.tmp/report_fix_20261202/pytest-final -o addopts= -q`；[日志](../../.tmp/report_fix_20261202/pytest-final.log)。
- Node：**100 passed**；使用 `XBORDER_TEST_PYTHON` 指向本包 `.venv/Scripts/python.exe`，`node --test tests/workbench.test.mjs`；[日志](../../.tmp/report_fix_20261202/node-final.log)。
- `npm.cmd --prefix ../.. run check` 与 `run pack:check` 均退出 0；[语法/包配置](../../.tmp/report_fix_20261202/check.verified.log)、[打包清单](../../.tmp/report_fix_20261202/pack-check.verified.log)。包名、private、分发列表未改，未发布。
- 标准 `npm test` 的原始结果为 **1058 passed / 147 errors**：既有 `.tmp/pytest` 访问被拒绝，未改测试或断言；改用新临时目录后完整套件全绿。[原始失败](../../.tmp/report_fix_20261202/npm-test.log)。默认 npm 缓存也曾被系统拒绝，改为包内临时缓存后 `pack:check` 成功。
- 静默兜底检查：本次展示链路没有新增静默替代；未知终值/税率不冒充零或已核验值；银行政策假设已显式披露。R03 股数冲突、R08 汇率来源/日期等未触及问题仍待处理，不能据此宣称全系统无静默兜底。
- 验收是原审计数据的离线回放、Markdown 内容检查及面板组件测试；没有重新拉取或核实全部外部资料，也未做真实浏览器、打印分页或部署验收。“首页”指标题和结论区域，不代表已验证某一纸张分页。

## 改动文件与 diff stat

| 文件 | 新增 | 删除 |
| --- | ---: | ---: |
| `engine/xborder/report.py` | 77 | 73 |
| `engine/xborder/caveats.py` | 24 | 0 |
| `engine/xborder/models.py` | 2 | 1 |
| `engine/xborder/workbench.py` | 2 | 0 |
| `tests/test_report_review_fixes.py` | 95 | 0 |
| `tests/workbench.test.mjs` | 22 | 0 |
| 本验收文档 | 58 | 0 |

共 7 个文件，新增 280 行、删除 74 行，增删合计 354 行；恢复旧代码 0 行。此统计包含新增测试/文档，不含原有未跟踪文件和 `.tmp` 生成证据；未 staging 或 commit。
