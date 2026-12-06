# XBorder 三个截图的诊断与旧目录清理（2026-11-12）

> 历史审计记录：2026-11-28 路径已迁移，当前源码/安装/打包根为 `<repo>/packages/xborder`，Python 为该包 `.venv/Scripts/python.exe`。下文旧目录和旧安装命令仅记录当时状态，不应继续执行；见 [收拢记录](../../../../docs/xborder-standalone-retirement-20261128.md)。

本次按用户要求只诊断及清理，不修改业务代码，不重装或重启 DSH。
独立项目：<legacy-workspace>/dsh-xborder，codex/business-research，提交 01ed7d359e1b2055a90e11fa707b1cc8f4cce990。

## 1. 海油市场、证券与价格错配

- 截图输入 600938.SS，但结果是 0883.HK、HKD 22.84。
- 诊断时，正在运行的 http://127.0.0.1:3009/xborder/research GET 返回 engineDir=<legacy-workspace>/trade_eyes_keeper/dsh-xborder/engine，pythonCommand=python。
- Desktop 磁盘上的 dsh-xborder 包版本已是 1.2.1；index.js、config.py、identity.py 均与独立项目一致。安装文件更新不证明已运行的 Host 使用了新引擎。
- 检查的 Desktop 顶层 YAML 中没有发现 engineDir 设置；尚未确定旧引用来自存活实例还是其他配置层。
- 用独立项目和同一份已有缓存离线重放 600938.SS，结果保留 A 股/CNY，缓存价 30.23，7% 结果 26.28；这些是复现值，不是当前行情或合理估值背书。
- 根因范围已明确：实际研究入口仍指向旧源码，旧版别名解析会转回主代码。重装后必须核对正在运行的 engineDir 和请求/返回证券一致性。

## 2. 茅台出现 2507.19 与 1505.37 两套估值

同一份已缓存真实数据，在独立版 1.2.1 仍能复现：

| 参数 | statement driver | 原财务估值链 |
|---|---:|---:|
| 基准收入增速 | 13.684964% | 3.817947% |
| 基准净利率 | 47.924442% | 48.313080% |
| 派息率 | 51.904762% | 75.109266% |
| 7% 结果 | 2507.189438 | 1505.369750 |

- drivers.py 的 _statement_scenarios 独立使用历史 P20/中位数/P80，_project 再将增长率重复外推。
- pipeline.py 先 derive_assumptions，又 build_driver_model；evaluate 用 driver 的预测，cross_check 再运行 generic。
- 通用敏感性、热力图及隐含增长率仍使用 valuation.project，不必然与主估值的 driver 同源。
- 这是两条假设/计算链并存的实现问题。尚未验证任一价格合理，不能直接把较低数字当成正确答案。
- 本次回执 diagnostics.trend_break=False；问题不是触发后的截断失效，而是 driver 根本没有沿用同一套基准假设。

## 3. 净利率被标为毛利率

- drivers.py::_history_summary 在 statement 分支计算 net_income/revenue，却写入 gross_margin 字段。
- UI 将 gross_margin 展示为“毛利率”。因此约 47.9% 的净利率与上方约 91% 的毛利率同时出现。
- 这项标签/数据字段错误已由源码直接确认，尚未修改。

## 4. 华能、大唐 EPS 指数异常及亏损被隐藏

旧引擎的 1816.HK 报告可用现有缓存离线复现截图。
华能 0902.HK 的缓存 EPS 为：2019 0.01，2020 0.04，2021 -0.80，2022 -0.65，2023 0.35，2024 0.46，2025 0.75。

- 以 0.01 为基数，0.75/0.01×100=7500，算术本身没有出错；低基数让同行图严重失去可比性。
- history.py::indexed_trajectory 将非正值的 index 设为 None。
- client.js::PeerTrajectoryChart 再 filter(Boolean) 后连成一条 polyline，跳过亏损年份而跨年连接，隐藏了中途亏损。
- 首尾 CAGR 也不能单独表达中途亏损与周期复苏；不能将该图解释成稳定盈利增长。
- 缓存还有由 net_income/eps 推导的股份数，华能不同年份差异很大。需核对归母利润、普通股收益扣减与加权股数口径；目前未核验源报表，不能宣称基础 EPS 数字已错。

## 5. 清理结果及重装边界

- <legacy-workspace>/trade_eyes_keeper/dsh-xborder 已移除，路径不存在。
- 原目录的 .git 已缺少 HEAD 等文件，只剩部分目录；归档保全现存文件，不声称这是完整可运行的旧 Git 仓库。
- 完整备份：<legacy-workspace>/trade_eyes_keeper/.tmp/xborder-retired-20261112/old-directory.zip。
- 279 个文件逐一 SHA256 核对通过，清单为同目录 manifest.json。
- ZIP SHA256：bb29a149bbb3b02cff4c7e35732d2a50854057f82aa1eccc45a9f3c35ca60d4d。
- 递归操作遇到不同执行身份的 ACL 限制；归档尝试部分移动后，重新核对剩余文件均在完整 ZIP 中，再移除残留。retired-tree 是额外的部分归档，恢复应以完整 ZIP 为准。
- 未改动独立项目业务代码、原 xborder_research 目录、其他主工程工作或 DSH 凭据/配置。
- 用户将自行让 DSH 重装；安装源应使用 <legacy-workspace>/dsh-xborder 或其 dist/dsh-xborder-1.2.1.tgz，不能再指向被移除路径。
- 重装后核对运行入口，不仅检查 package.json。重装不解决上述估值、指标标签和图表问题。

## 复现材料

<legacy-workspace>/trade_eyes_keeper/.tmp/xborder-correctness/ 下保留 maotai.json/md、cgn-old.json/md、cgn.json/md、cnooc-a.json/md。
全部使用现有缓存，未发起文本模型调用或报告检索。复现数据不代表当前市场报价。
