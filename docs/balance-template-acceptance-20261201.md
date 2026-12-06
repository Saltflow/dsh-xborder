# 行业资产负债表模板修复验收（2026-12-01）

> 历史记录，路径已迁移。工作区及用户目录已泛化为占位符；原结论、日期、提交与证据引用保留。旧安装命令不作为当前指引；当前包根为 `<repo>/packages/xborder`。

工作目录：`<repo>/packages/xborder`；分支 `main`；基线 `c7b5c5735c7afbfae045ce5462fe00157f9adb70`。本次不 commit、不部署、不迁移安装路径。

## 根因与范围

- 普通 A 股 fetch_a 固定请求 GBALANCE，并吞掉空结果异常；银行归母权益成为 None，最终误报 positive equity。
- 复用既有 profile_for：bank → BBALANCE，insurance → IBALANCE，其他已识别行业 → GBALANCE；未知行业维持报错。未改行业识别规则及估值公式。
- 保险 insurance_financials 原有 IBALANCE 分支确实存在，但只服务专项披露补充；此前不覆盖普通 A 股年度取数。
- 年度和中期现金映射一致，按原有同期间及披露日期门槛选锚；不以季度数冒充年度。
- 股本金额不当作股份数；保留原有股数对账及 A02 日期提示。少数股东权益和股本金额保存在按期间的 balance_sheet 证据，不扩展全局模型。

## 实际接口与映射

来源：东方财富 `https://datacenter.eastmoney.com/securities/api/data/v1/get`，参数 reportName、columns=ALL、filter=(SECUCODE="代码")；本次直接联网，完整 URL、获取时间及原始响应保存在 `.tmp/balance-live/*.SH.json` / `000001.SZ.json`。
招行 GBALANCE 实测 0 行；BBALANCE 102 行。平安银行 BBALANCE 120 行，人保 IBALANCE 44 行，平安 IBALANCE 84 行。另以茅台 GBALANCE 104 行核对通用字段。

| 统一字段 | BBALANCE | IBALANCE / GBALANCE |
|---|---|---|
| equity | TOTAL_PARENT_EQUITY | TOTAL_PARENT_EQUITY |
| total_equity | TOTAL_EQUITY | TOTAL_EQUITY |
| minority_equity | MINORITY_EQUITY | MINORITY_EQUITY |
| share_capital | SHARE_CAPITAL | SHARE_CAPITAL |
| cash | CASH_DEPOSIT_PBC | MONETARYFUNDS |

实测权益等字段名相同，现金字段不同。银行现金项是现金及存放中央银行款项，报告保留“非自由可分配现金”说明；银行沿用原有分红代理，不将该款项新增为可分配现金。

### 2025-12-31 年度映射值（人民币亿元）

| 证券 | 模板 | 披露日 | 归母权益 | 总权益 | 少数权益 | 股本金额 | 现金项 |
|---|---|---|---:|---:|---:|---:|---:|
| 600036 | BBALANCE | 2026-03-28 | 12728.75 | 12808.99 | 80.24 | 252.20 | 5750.15 |
| 000001 | BBALANCE | 2026-03-21 | 5511.84 | 5511.84 | 未知（null） | 194.06 | 2542.25 |
| 601319 | IBALANCE | 2026-03-27 | 3089.91 | 4201.89 | 1111.98 | 442.24 | 259.84 |
| 601318 | IBALANCE | 2026-03-27 | 10004.19 | 14159.88 | 4155.69 | 181.08 | 7456.79 |

### 最新资产负债表与运行结果

| 证券 | 最新期末 | 披露日 | 最新归母权益（亿元） | 运行状态 / 原有模型 |
|---|---|---|---:|---|
| 600036 | 2026-09-30 | 2026-10-31 | 13819.86 | ok / 银行简化代理 |
| 000001 | 2026-09-30 | 2026-10-24 | 5567.01 | ok / 银行简化代理 |
| 601319 | 2026-09-30 | 2026-10-31 | 3359.73 | ok / 保险集团 ROE/分红代理 |
| 601318 | 2026-09-30 | 2026-10-29 | 10443.66 | ok / 保险集团 ROE/分红代理 |

招行最新归母权益 1,381,986,000,000、总权益 1,390,466,000,000、股本金额 25,220,000,000、少数权益 8,480,000,000，与用户所给记录一致。平安银行少数权益原始 null 保留未知，不按0补齐。
最终估值沿用既有规则，权益锚为 2026-09-30；年度历史保持 FY2025。期末至报价日余额变化未重构，报告保留该限制及股数期末口径提示。

| 银行 | 现价（2026-12-01，元） | 7%悲观 | 7%基准 | 7%乐观 | 基准相对现价 | FY2025 NIM / 拨贷比 |
|---|---:|---:|---:|---:|---:|---|
| 600036 | 42.34 | 17.86 | 45.44 | 99.98 | +7.32% | 1.87% / 3.68% |
| 000001 | 12.16 | 2.75 | 11.60 | 45.05 | -4.62% | 1.78% / 2.33% |

四只证券都取得资产负债表并完成原有模型，无剩余暂停项。保险结果保留 ROE/分红代理标注，不代表专用经营或偿付能力模型通过验收；本次不另报保险目标价。

## 拒绝与静默兜底检查

- A07 区分 empty、source_failed、missing_period、missing_field、conflict、stale；记录原输入、模板、行业、字段、来源 URL/hash/获取时间、报告期、披露/更新日期；未知日期明示未知。
- 失败时不试其他模板、不改用其他期间、不以 BVPS×股数补归母权益；replacement_input=null，action=pause_valuation。
- JSON caveats、报告提示条、面板及 snapshot 回放一致显示“该行业资产负债表接口不可用”，旧估值、敏感性、热图和对照价格清空。
- 银行缺 NIM 或拨贷比明确拒绝；移除缺拨贷比按0继续估算。缺收入增速亦明确拒绝。专用模型正常情形公式不变。
- 本次新增/修改链路未发现保留的静默替代。未触及存量待处理：港股 fetch_hk 中归母权益缺失后使用 BVPS×股数的既有推导分支，未在本次改写或宣称修复。

## 验证与边界

- 最终 Python 全量及 Node 结果见下方日志；覆盖三模板按行业选择（同一个虚构 ticker）、五字段映射、中期映射、六类拒绝、旧价格清空和面板/报告/回放一致性。
- `npm --prefix ../.. run check` 通过；`npm --prefix ../.. run pack:check` 通过。
- 标准 `npm --prefix ../.. test` 已执行，但固定 `.tmp/pytest` 被 Windows 拒绝访问；原始失败日志保留 `.tmp/balance-npm-test.log`。不改权限或测试入口，完整 pytest 使用新 basetemp，Node 按同入口单独执行。
- Python 日志 `.tmp/balance-pytest-final.log`；Node 日志 `.tmp/balance-node-full.log`；打包清单 `.tmp/balance-pack-check.log`；归档对源文件哈希收据 `.tmp/balance-live/package-receipt.json`。
- 四股真实完整研究 JSON/Markdown：`.tmp/balance-live/<代码>-report.json` / `.md`。只验目标证券，以自身为显式同行候选，经正常发行人去重后无同行；未扩展行业研究资料链。
- UI 为 Node 组件/Host 验证，未启动桌面或宣称桌面实机验收。未发布 npm，包名/private/files 保持不变；原有未跟踪文件未改动。
