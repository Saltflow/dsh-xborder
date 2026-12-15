# r20：最终现金流状态与披露一致性修复

> 文中 codex-jobs/ 及运行产物为本地证据，不随仓库发布；路径仅作追溯说明，非公共下载链接。

验收日期：2026-12-09。仅修复披露及证据状态，不改变公式、资金门槛、派息政策、路由政策或 CLI 退出码；未 commit。

## 根因与修复

- `engine/xborder/tech_usability.py:11`：由最终年度对象逐项检查最新连续三年 CFO/capex，分别记录 complete/partial/missing、年份、缺项、实际来源与官方核对结果。缺整个财年也计入缺项。
- 旧逻辑误把 `fills=[]`（本轮没有覆盖已有值）解释为“没有取得合格数值”；本次 00981 实际先从原币结构化接口取得数据，官方补数只核对，不能称重新填入。
- `engine/xborder/tech_usability.py:49`、`:101`：在最终对象组装及回放计算后重新生成 T01，保留原模型真实停算原因；不使用旧 `remaining` 推断最终缺项，不保留旧文案。
- `engine/xborder/tech_cash_source.py:189`：保存官方抽取观察值，供逐值核对；即使 fills 为空也保留取证结果。不改变填值策略。
- `engine/xborder/providers/hk_statements.py:67`：H01 缺项与核心停算判断读取最终对象；原接口失败说明明确标为原始回执。保留 01339 准则差异披露及计算派息标注。
- `engine/xborder/history.py:101`：C01 逐年附最终字段状态；原接口缺项与最终值分开披露，旧分红估算若不再采用也明确标注。A06 原已按最终对象统计，无需修改覆盖门槛。

## 五要素与边界

| 项目 | 本轮处理 |
|---|---|
| 触发 | 补数成功、失败、部分成功，或已有数据齐全而 fills 为空；原接口记录与最终对象可不同 |
| 可见措辞 | 已齐/缺哪些年度字段按最终值生成；实际填入与官方核对分开；资金缺口仍明确列为科技模型停算原因 |
| JSON | T01 `source_detail.final_cash_state`；原补数回执仍在 `supplement`，含 `official_observations`；H01 `final_values/missing_fields`；C01 `source_detail.evidence[year].final_fields` |
| 测试 | 三状态各覆盖 Python 的实际补数及最终对象组装、JSON/报告/回算，Node 的价格旁及披露面板；另外覆盖空 fills 与缺财年 |
| 影响范围 | 科技补数/代理 T01、港股 H01、现金流 C01；A06 作为一致性校验。保留全部原缺项停算与净支付比率完整窗口要求 |

## 实测与回归

每只独立空缓存、真实 `report <symbol> --refresh --verbose`，无外层重试；运行日期及报价日均为 2026-12-09。
命令、起止时间、首次抓取时间、退出码、缓存和报告路径分别在证据目录 `final/<symbol>/run.json`。

| 证券 | 最终模型 | base 买 / 卖（HKD） | 隐含折现率 | 最终披露摘要 |
|---|---|---:|---:|---|
| 00981 | statement 财务代理 | 16.320819515 / 32.918129843 | 4.162697807% | T01：FY2023–FY2025 CFO/capex 已齐，六项经官方原表核对；科技模型仍因约 54 亿 USD 资金缺口停算。A06：CFO/capex/FCF 7/7，现金分红 0/7，回购 1/7；净支付比率暂停。H01 仅列本期 dividends_paid 不可得 |
| 00728 | statement | 6.098636753 / 10.828643397 | 8.926111265% | H01 observed；A06：CFO/capex/FCF/现金分红 7/7，回购 0/7；净支付比率暂停 |
| 01339 | insurance_sotp | 5.237047301 / 7.152441935 | 7.281734630% | H01 partial_calculated_payout：派息是计算指标；现金流已由独立来源取得，但准则差异未调节。A06 覆盖与 00728 相同 |

三只本轮三情景买价、卖价、隐含折现率与 r19 共 27 个数值逐值不变；r19 与 r20 两组冻结输入各三只、禁网回算均无价格差异。新输入回算的 T01/H01/A06/C01 文案与实时报告逐字一致。

## 验证与证据

- 专项 Python：97 passed；完整 Python：1657 passed；Node：133 passed（新增 3 个三状态面板用例）。新增 Python 8 个用例，另调整一个旧用例使其输入与其声明的填值一致。
- `npm run check`、`npm test`、`npm run pack:check` 均 exit 0；使用隔离 monorepo 副本，复制文件 SHA 校验通过，`changed_in_copy=[]`，未使用原目录不可写的 `.tmp`。
- 证据根：`codex-jobs/20261207-2045-xborder-logic-loop/evidence/r20-disclosure/`；`acceptance.json` 保存三只全部相关披露原文、实测价格及离线回归结果；`all-verification.json` 保存三个检查的命令、退出码及副本哈希。
- `final/<symbol>/report.json` 与 `report.md` 是本次真实报告；`run_one.py`、`acceptance.py`、`verify.py` 可复核执行；`baseline/` 和 `baseline.json` 用于区分本轮修改与原工作区改动。
- 本轮未发现受影响链路中的静默兜底。保留限制：00981 原科技资金依据仍不足、现金分红及多数回购年份仍缺；00728/01339 回购不全，不能计算完整净支付比率；01339 准则基准仍待用户决定。
- 面板一致性由实际组件渲染自动化测试验证，本轮未做桌面 UI 操作或安装部署。
