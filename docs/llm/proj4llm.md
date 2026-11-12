## 2026-11-12 用户要求回滚到行业修复范围

撤回 1.3.0 报告研究候选；旧候选仍可从提交 516d238 恢复。
恢复原取数、缓存、Python 计算及 UI；保留身份/行业修复，版本 1.2.1。
不默认搜报告，不调用文本模型；不新增 20 类模型。新增 300 行须报告，删除不限。
测试与发布结果以本次回执为准；原版估值局限继续存在，不声明全面修复。

# XBorder 1.2.0 架构审计

当前开发入口：见 [主营业务识别改造设计](business_resolution_design.md)（2026-11-11），包含最新工作区核对、现状与目标架构、设计原则和验收条件。下文保留 2026-11-07 历史审计，不代表最新工作区的全部实现状态。

审计日期：2026-11-07（Asia/Shanghai）。
代码基线：`580dbe214d843bb426a3a9adc51a32b8c0f2aa65`。
范围：独立 `dsh-xborder` 插件；主项目的调度、Bot、生产部署不在本次范围内。

## 结论与发布状态

1.2.0 已推送到私有仓库 `Saltflow/dsh-xborder` 的 `main`，上传后使用
`git ls-remote` 核对完整提交一致。没有发布 npm，也没有执行 DSH 安装或生产部署。
主项目 `.gitignore` 已忽略此嵌套仓库；主项目原有修改没有纳入本次提交。

本次审计发现 **4 项 P1、4 项 P2**，全部有离线复现。常规测试通过并不能证明
跨币种判断、数据新鲜度、资本守恒或异常输入路径正确。
当前适合保留为研究原型；在以下 P1 修复前，不应将买入区间和新鲜度当作可靠验收结果。
这是一轮审计，未修改被审计的业务实现。

## 当前架构与所有权

```mermaid
flowchart TD
    UI[client.js: React 面板 / SVG 图表] -->|POST symbol| HOST[index.js: HTTP Host]
    HOST -->|spawn python -m xborder report| CLI[cli.py: CLI 与 JSON 序列化]
    CLI --> AUTO[autoprovider.py: 代码识别与动态同行]
    CLI --> PIPE[pipeline.py: 单次研究编排]
    AUTO --> CACHE[cache.py: HTTP 响应缓存]
    PIPE --> REPO[repository.py: CompanyHistory 装配]
    REPO --> PROVIDERS[Eastmoney / SEC / StockAnalysis / Yahoo]
    PROVIDERS --> CACHE
    PIPE --> EVENTS[events.py: YAML 事件读取]
    PIPE --> VAL[valuation.py: 假设 / 现金流 / IRR / 敏感性]
    VAL --> DIAG[diagnostics.py: 增长质量诊断]
    DIAG --> EVENTS
    PIPE --> BUNDLE[ReportBundle]
    BUNDLE --> REPORT[report.py + history.py: Markdown 与指标]
    BUNDLE --> JSON[CLI JSON 文件]
    JSON --> HOST
    REPORT --> HOST
    HOST -->|重新计算摘要指标| UI
    IMPORT[events-import: Agent / 研究员候选] -->|覆盖写入| EVENTFILES[包内 data/events YAML]
    EVENTFILES --> EVENTS
```

| 边界 | 当前职责 / 状态归属 | 审计判断 |
| --- | --- | --- |
| Web 面板 | 输入、浏览器请求、图表、结果状态；2566 行 | 不直接抓取市场数据，方向合理；单文件职责偏多 |
| Host | 输入校验、Origin 检查、子进程、临时文件、JSON 转换；565 行 | 传输层还承担估值区间和同行指标计算，形成第二套业务口径 |
| CLI / pipeline | 配置、代码识别、顺序编排、Markdown/JSON 输出 | 每请求独立 Python 进程，隔离简单；没有任务级取消/排队合同 |
| repository / providers | 跨来源归一化为 CompanyHistory；同行失败可降级 | 金额币种在内部模型有描述，但传出 JSON 后失去强约束 |
| diagnostics / valuation | 增长锚、行业模型、三情景、IRR、敏感性 | 模块分离已建立；缺失数据和资本分配合同仍不完整 |
| events | 包内 YAML + CLI 导入覆盖 | 候选、已审核事实、运行时编辑共享一个可变目录 |
| cache | URL+参数的共享磁盘缓存，正文和元数据分文件 | 无 TTL、无内容一致性校验、无原子成对提交 |
| 分发 | 私有 Git + 本地 tarball，内含 Python 源码 | 不依赖主项目 src；仍手工复制研究源码和测试，存在双份维护风险 |

Host 默认将 HTTP 缓存放在用户目录 `~/.cache/xborder-research`，通过
`XBORDER_CACHE_DIR` 传给 Python；直接运行 CLI 时，默认缓存、报告、快照和事件位于
`engine/` 下。`events-import` 的默认事件写目录也在安装包内，和 Host 的运行时缓存隔离不同。
Host 生成的 `report.md`、`bundle.json` 位于每次请求的临时目录，返回后删除。
当前没有把请求参数、代码提交、事件版本和每个实际读取的缓存哈希绑定到一份持久运行清单。

## 已复现的问题

### A1 · P1：跨币种 hurdle 与报价直接比较，能反转买入判断

位置：[index.js:279](../../index.js#L279)、[report.py:1132](../../engine/xborder/report.py#L1132)、
[valuation.py:511](../../engine/xborder/valuation.py#L511)。继承自此前版本。

Python `evaluate` 以财报币种现金流计算 hurdle 和 IRR；Host 与 Markdown 却将
`current_price`（报价币种）直接和 hurdle 比较，并按报价币种标记 hurdle。
历史估值中枢与报价叠图也存在同类单位混合。

复现：HKD/CNY 汇率设为 0.9，当前价 HK$21.465，7% hurdle 为 CNY20.335，
应换成 HK$22.595。IRR 算得 7.9005%，但界面返回 `hold`，报告写
“仅满足5% hurdle，不满足7%”，并显示买入价 HK$20.34。

建议：Python 只保留一套价格判断，输出显式 `value/currency/basis/as_of`；
输出报价币种 hurdle 时统一除以当前汇率。Markdown、摘要、场景表、热力图、
历史中枢必须逐项确认单位，不能只修一个标题或主卡片。
验收：跨币种状态与 IRR 一致；同币种结果保持；每个图轴/数值携带可追溯单位。

### A2 · P1：缓存没有新鲜度合同，正常界面请求永久重用旧数据

位置：[cache.py:105](../../engine/xborder/cache.py#L105)、
[cache.py:172](../../engine/xborder/cache.py#L172)、[index.js:387](../../index.js#L387)。继承问题。

JSON/text 缓存命中且 `force=False` 就直接返回，不检查 `retrieved_at`。
Host 调用 CLI 时不传 `--refresh`，用户重新点击研究也无法刷新。
报价、汇率、财报和最新同比均受影响。前端 `fetch(cache: 'no-store')`
只作用于浏览器 HTTP 缓存，不会刷新 Python 的市场数据缓存。

复现：缓存时间改为 `2000-01-01`，在线模式仍返回 `from_cache=True`，网络调用为 0。
它不必把日期标成今天才构成问题：界面虽能展示旧报价日期，但模型仍正常输出交易区间。

建议：按行情/汇率/财报制定 TTL；区分正常命中、过期、刷新失败后降级；
提供有界的显式刷新入口，并将新鲜度作为结果质量字段传到展示层。
验收：过期行情发起获取；offline 不联网；网络失败只在明确政策允许时展示带 stale 标记的数据。

### A3 · P1：收入诊断成为所有模型的强依赖，缺收入会击穿金融模型

位置：[valuation.py:60](../../engine/xborder/valuation.py#L60)、
[diagnostics.py:229](../../engine/xborder/diagnostics.py#L229)。1.2.0 新增回归。

`derive_assumptions` 在区分金融和非金融前无条件执行增长诊断。
诊断把可能为 `None` 的收入 CAGR/近期增长直接按百分数格式化。
repository 接受“有净利润、缺收入”的历史，并仅对年数不足给提示；金融模型本来
可以使用净利润、ROE、权益、股本运行，因此缺收入不应让整个报告异常退出。

复现：保留 7 年净利润、ROE、BVPS、股本，仅将 revenue 置空，
得到 `TypeError: unsupported format string passed to NoneType.__format__`。

建议：按模型明确最小必需字段，诊断返回可缺省的值和原因；非核心指标缺失显示未知。
不把缺失填成 0，也不由格式化代码决定模型能否运行。
验收：金融缺收入可降级；非金融缺关键收入返回结构化“不适用”；1/2 年数据也不崩溃。

### A4 · P1：回购只减少股份，不扣资金/权益，造成无成本增厚

位置：[valuation.py:357](../../engine/xborder/valuation.py#L357)、
[valuation.py:398](../../engine/xborder/valuation.py#L398)。继承问题。

金融模型的权益递推为上一期权益加未分配利润，同时按回购率减少股份；
没有回购价格、支出和资金来源，也没有从权益扣减回购成本。
非金融模型同样减少股数，但没有从可分配资金或权益中体现成本。
“不再把回购计入股东现金流”不能代替回购资金的扣除。

复现：金融样例一年后，无回购为权益 168、股份 10、BVPS 16.8；
10% 回购为权益仍 168、股份 9、BVPS 18.6667，实际模型扣款为 0。
默认按历史股份变化推导回购，故不只影响手动参数。

建议：先定义资本分配账本及回购价格假设，让分红、回购、留存、融资满足资金守恒；
无法合理确定回购价格/资金时，不自动提供无成本增厚。
验收：回购必须消耗资金；期末权益和股本能勾稽；资金不足不允许无约束回购。

### A5 · P2：事件层只有提示，没有兑现“剔除并购增长”的计算承诺

位置：[diagnostics.py:235](../../engine/xborder/diagnostics.py#L235)、
[events.py:96](../../engine/xborder/events.py#L96)。1.2.0 新增。

事件仅追加 rationale、flags 和置信度，不改变用于增长锚的收入序列，也不应用
已披露的 acquired_revenue/acquired_net_income。现有解释却声称“未把并购增长外推”。
此外 `data_complete` 用收入或利润任意一个非空就判完整；只披露并购利润也会
关闭“未量化并表收入”的标志。

复现：末年收入从 150 跳到 200，同一历史分别附无事件、未量化并购、
已量化并购收入 50/利润 10，三者 base 假设完全一致，收入增长均 10%。
未量化情形的解释同时写“未把并购增长外推”。只填利润也不再告警收入缺失。

建议：先把解释收敛为“只作风险提示”，再设计带币种、期间、并表口径和审核状态的
reported-to-organic bridge；不在输入未齐全时暗示已完成剔除。收入/利润完整性分开判断。
验收：已审核且可比的量化事件产生可追溯桥接；未知贡献保留未知；未审核事件不冒充确认事实。

### A6 · P2：无效事件导入会覆盖既有记录，且成功退出

位置：[cli.py:203](../../engine/xborder/cli.py#L203)、
[events.py:207](../../engine/xborder/events.py#L207)、[events.py:227](../../engine/xborder/events.py#L227)。1.2.0 新增。

逐行验证跳过非法输入后，CLI 不检查接受数量，也不保留原记录，直接覆盖同名 YAML。
`--out` 虽允许选目录，默认仍是安装包的可变事件文件；缺少事件 ID 合并、替换语义及历史版本。

复现：先保存 1 条有效事件，再导入仅含非法 type 的候选；输出 `0 accepted`、退出码 0，
重新读取的事件数变成 0。

建议：先完整验证再原子提交；全部失败时非零退出且保留旧文件；按 event_id 合并，
显式区分 merge/replace；用户事件放外部状态目录，安装包只提供只读种子。
验收：全错输入不变更，部分错误可审阅，重复导入幂等，升级安装不丢用户事件。

### A7 · P2：Host 重算同行指标，Python 与界面出现不同 PE

位置：[history.py:136](../../engine/xborder/history.py#L136)、[index.js:172](../../index.js#L172)。继承问题。

Python `peer_metrics` 优先用 TTM 净利润/当前股本；Host `metricsFor` 固定用最后年度 EPS。
这两条路径面向同一公司、同一个 JSON，却给出不同的当前估值。重复计算还覆盖 CAGR、
TSR 分解、滚动中枢，任何模型修正都需要跨语言同步。

复现：现价 20、年度 EPS 2、TTM 净利润 40、股本 10，Python 当前 PE=5，Host PE=10。

建议：核心指标由 Python 统一产出，JSON 声明 TTM/年度口径；Host 只校验、转换展示格式。
验收：同一 bundle 在 CLI、Markdown、Host 与 UI 数值一致，缺失值和负利润也有契约测试。

### A8 · P2：缓存正文/元数据非原子提交，读取时不校验哈希

位置：[cache.py:68](../../engine/xborder/cache.py#L68)、[cache.py:79](../../engine/xborder/cache.py#L79)。继承问题。

正文先写、meta 后写，两个文件没有原子事务；读取仅验证 JSON 可解析，不验证 SHA-256。
多个研究进程共享缓存，强制刷新、网络获取和异常中断均可能留下不同代的文件对。

复现：在写入新正文 price=99 后、提交新 meta 前注入 OSError；读取仍成功，返回 price=99，
但宣称的 SHA 是旧 price=10 的 SHA，`hash_matches=false`。

建议：先校验内容哈希；将正文/meta 放单个原子 envelope，或用不可变内容文件加原子索引，
并加请求键级并发控制。仅给两个 write 各加一次 rename 仍不能保证成对一致。
验收：中断/并发后只能读到完整旧版或完整新版，不能返回假 provenance。

## 其他架构风险与未验收边界

- 生命周期：UI 卸载会 AbortController.abort，但 Host 没把连接关闭传给 Python；
  每个合法 POST 都能独立 spawn，未见并发上限或合并同标的请求。默认最长 300 秒、
  可配置到 900 秒。建议引入有界执行器、取消传播和插件退出清理；本轮未做资源压力测试。
- HTTP 权限：Host 有 Origin 检查、16 KiB 请求体上限、标的正则和无 shell 的 argv 调用。
  未检查 DSH 宿主的监听地址/鉴权实现，不能据此宣称外网安全或存在可利用的外网漏洞。
- 复现能力：Cache 的 `manifest()` 未接入运行输出，CLI JSON 无 schema/version/代码提交字段，
  Host 成功返回前删除原 JSON 和 Markdown 文件；未来刷新缓存或修改事件后，旧输出不保证可复现。
- 发布结构：`xborder_research` 与 `engine/xborder` 两份 Python 源码目前一致，但没有自动同步门禁；
  本次发现新增诊断测试漏复制，已在上传前补齐。建议选择唯一源码或构建时复制并核对 manifest。
- 覆盖率：24 项插件测试主要覆盖纯函数；无 Host 生命周期测试、跨语言指标对照、
  缓存新鲜度/原子性、输入错误覆盖保护和 DSH UI 端到端验收。审计脚本不应替代后续正式回归测试。
- 数据真实性：事件 YAML 的 status 为 needs_review；本次只审核结构和影响路径，
  未重新核对年报原文、未认可其中的交割日期/持股比例或并表金额，也未调用外部行情或模型服务。

## 修复顺序与验收计划

| 顺序 | 架构调整 | 对应问题 | 完成标准 |
| --- | --- | --- | --- |
| 1 | 明确 Money/价格口径和可空数据合同，Python 输出唯一判断 | A1、A3、A7 | 跨币种状态与 IRR 一致；缺收入不击穿金融模型；同 bundle 指标一致 |
| 2 | 建立新鲜度政策、缓存原子提交及内容校验 | A2、A8 | 过期/离线/降级可区分；中断不产生假哈希 |
| 3 | 明确资本分配资金账本，再调整回购模型 | A4 | 分红、回购、留存、融资守恒并有经济口径测试 |
| 4 | 分离事件候选与已审核事实，安全导入并定义 organic bridge | A5、A6 | 无效输入不丢旧记录；解释与实际计算一致 |
| 5 | 统一发布源码、加 JSON schema/运行清单、有界子进程执行器 | 其他风险 | 可复现、可取消、可打包部署；最后做真实 DSH 安装验收 |

优先保持现有 Python 领域层和 DSH 传输层边界，不要求把独立插件并入主项目的
调度或研究平台。先建立以上可验证的合同，再拆分大文件；仅拆文件不会解决当前错误。

## 验证与复现

- 插件既有测试加同步后的诊断测试：24 项通过。
- 主项目 `tests/validation/`：7 项通过；使用 `-o addopts=` 绕开环境缺失的 pytest-cov 参数，
  未声明覆盖率门槛通过。
- `node --check index.js`、`node --check client.js` 通过。
- 本地 `dsh-xborder-1.2.0.tgz`：37 个文件，110190 bytes；清单、Python 语法及常见凭据模式检查通过。
- tarball SHA-256：`f30279446c7cded75ecd36896799d8baa5116dac4f2955a54285a437682a6659`。
- tarball 独立安装、Host import、事件/诊断模块 import、包内 2 条事件读取通过。
- 实际 DSH 插件重载、真实网络数据正确性、生产发布均未验证；以上不是这些环节的通过证明。

所有审计样例使用明确标注的合成测试夹具，不是市场数据，不生成对外金融报告。
复现记录：[audit_evidence_20261107.json](audit_evidence_20261107.json)。
其中只将临时文件路径规范化为占位符，错误消息和数字保持原样。

在本仓库根目录执行：

```powershell
New-Item -ItemType Directory -Force .tmp | Out-Null
python -X utf8 docs/llm/audit_repro_20261107.py > .tmp/audit-20261107-python.json
node docs/llm/audit_repro_20261107.mjs .tmp/audit-20261107-python.json
```

Python 脚本还会输出完整跨语言夹具；JS 脚本消费同一 bundle，避免手工拼接两套期望。
脚本不联网，临时目录自动清理。记录的是基线缺陷的现状；修复后应把正确行为写成正式回归断言。
