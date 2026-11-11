# XBorder 主营业务研究插件

低频、按需调用的 DSH 插件。用户选择上市证券后，检索公开披露，提取主营与重组证据，使用 Python 业务模型生成逐年情景、每股估值及报告。没有后台拉数或交易执行。

## 开发与安装

独立仓库包含 Host、Client、Python 引擎、资料和完整测试，不依赖 trade_eyes_keeper。

```powershell
python -m venv --system-site-packages .venv
.venv/Scripts/python -m pip install -e .
New-Item -ItemType Directory -Force .tmp | Out-Null
.venv/Scripts/python -m pytest --basetemp=.tmp/pytest -q
node --test tests/research_host.test.mjs
npm run pack
```

通过 DSH 插件管理安装本地包；无需 npm 账号。插件配置 `pythonCommand` 指向上述虚拟环境 Python。`engineDir` 默认包内 engine，`cacheDir` 是用户运行目录。优先使用 DSH 的 web.search/fetch、llm.prepareCall 和 agentDefaultModel；这些服务缺失会明确报告，不自行读取 API 密钥或退回猜测模型。

## 研究与重放

保持 `/xborder/research` 的 POST `{ "symbol": "600938.SS" }` 入口。报告选择保留输入的上市证券；A/H 共享发行人，行情和报价币种分别处理。

研究结果的 `schema_version` 为 3。包含 `research_context`、`scenarios`、`pro_forma`、`sensitivity`、`transaction_matrix` 和明确状态。`ok` 是代码及数据契约通过，不代表投资结论已经由人工核实；`partial` 保留亏损/资金缺口等路径；`unavailable` 不生成估值。

```powershell
cd engine
../.venv/Scripts/python -m xborder research-contract
../.venv/Scripts/python -m xborder report 600938.SS --research-input context.json --offline --out report.md --json result.json
```

没有研究上下文时，CLI report 不再静默运行旧通用估值。历史数值工具保留用于回归比较，生产报告入口统一使用 research_context + simulation。

## 模型边界

- 以有来源的分部主营证据分类，不能由代码或公司名称决定模型。
- 现有 20 类业务计算分支包括煤炭、油气、火电、水电、风电、光伏、核电、银行、财险、寿险、航运、电信、互联网、游戏、医药、饮料、家电、铁路、港口和煤化工。
- 参数有单位、逐年数值、依据类型、说明与证据引用；缺失不能补零。期望路径属于研究假设，不能冒充已发生事实或已披露指引。
- 混业采用持有权益比例口径，各分部金融业务 PB、经营业务 PE 加总，加上剩余总部净资产并扣除总部费用资本化值。它不是法定合并报表；需要明确分部权益分配和对账。
- 重组历史保留上市公司、标的资产、备考三个序列；当前与待交割情景分开。日期和融资股数敏感性是显式研究假设，不是已发生事实。
- PDF 仅解析文字页；扫描件、缺页、未知披露日期、证据冲突和关键资料不足都必须显示缺口。
- 历史记录不代表行情仍然新鲜；每次点击都重新发起研究。

代码和离线 fixture 通过不能替代真实披露案例验收。完整验收范围及当前实测记录见 [实施记录](docs/llm/implementation_20261111.md)。
