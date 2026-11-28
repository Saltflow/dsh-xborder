# 跨市场投研 · XBorder — DSH 插件

在 DSH Web UI 左侧栏新增 **跨市场投研** 面板。输入公司代码后，插件自动：

1. 选择 3–5 家跨市场同行；
2. 拉取最近 7 个财年的经营、估值与股东回报数据；
3. 按能源 / 金融 / 消费模型做 7 年三情景预测；
4. 计算 5% / 7% / 9% hurdle 对应的买入价；
5. 在面板中展示结论、价格纪律、情景表和完整 Markdown 报告。

**不需要使用 CLI。** CLI 只是 Host 半内部调用的研究引擎入口。

## 使用

1. 打开 DSH Web UI。
2. 点击左侧栏的 **跨市场投研** 图标（在日K看板下方）。
3. 输入 `601088`、`600036`、`600519`、`600900`、`00700`、`00939`、`D05.SI`、`8306.T` 等代码。
   任意 A 股/港股代码会自动识别行业并发现同行业同行；美股/新加坡/日本暂走内置池。
4. 点击“开始研究”；耗时取决于数据接口，可复用本地缓存。
   首页会列出最近研究过的公司（24 小时内且无 stale 标记的显示为“缓存有效”），点击即可重跑。
5. 面板会显示：
   - 当前价 / 7% 买入价 / 5% 卖出价 / 当前价 IRR；
   - 是否满足 7% hurdle，以及还需下跌多少或安全边际；
   - 股价 vs 滚动估值中枢 vs 5%/7%/9% hurdle；
   - ROE（或 EPS/FCF）历史 + 三情景预测；
   - 金融股的 BVPS/DPS 历史 + 预测；
   - 过去 7 年 TSR 拆解（增长 / 股息 / 估值变化）；
   - 同行散点（增长 vs 估值，点大小 = ROE）；
   - 可编辑的估值假设、逐年现金推导、单变量敏感性及完整 Markdown 报告；
   - 可选的投资者股息税情景及 ROIC/FCFF 对照；不再提供热力图。

图表控制：可切换基准/悲观/乐观、三情景/仅选中、含预测/仅历史，
以及同行市场（全部/A/H/US/SG/JP）。情景与时间范围只影响预测图；同行市场只影响同行对比表/散点；
价格图始终是历史价格与当前 hurdle。所有图表数据同时写入 Markdown 报告第 9 节。

## 有限储量、投资者税与 ROIC

- 中国神华 A/H 共用重组后合并披露。模型把期末 JORC 可售储量按报价日前的采量滚动扣减，
  以归母现金代理分摊至自产煤和其他业务，按报价日起每满 12 个月折现。基准用前三季度年化值；
  低/高分别取半年、单三季和前三季年化样本中各经营变量的低/高值。
- 工作台可逐情景调整采量、储量变化、单位采矿现金、已含和计划开发支出，以及其他业务现金。神华新街投产只调整产能、现金支出与权益份额。
- 金属和非金属矿按矿体分别使用地质可采量，或以披露的许可期限和产能估算可生产商品量。多金属伴生产品如已计入同一矿的收益，仅扣一次原矿。仅有分红依据的结果标为有限期股息现值。
  神华默认的其他资产价值按利润占比分摊账面权益，是研究假设。手工计划也支持公司 FCFF、FCFE 或每股股息；
  缺少生成依据且没有完整手工计划时，报告列出缺项并停止估值。
- 港股用户可选择沪/深港通、H 股/非 H 股和内地个人持有情景。国内股息扣税适用
  [财税〔2014〕81号](https://fgk.chinatax.gov.cn/zcfgk/c102416/c5204006/content.html)或
  [财税〔2016〕127号](https://fgk.chinatax.gov.cn/zcfgk/c102416/c5203646/content.html)；
  税率适用日期按模型核验快照确定。需明确采用预测派息假设，仅对 DPS 路径计算税后价值。
  FCFF/FCFE 可分配能力不是实际分红，不能机械扣税；有来源的历史每股股息可按选定日期政策显示参考扣税，
  但其可能是财报代理值，不是实际到账凭证。境外预提和退税未知时不称最终到账。
- 核电项目分别标明投产日期、工期、造价的披露或估计依据；期前均摊推算不是实际已付。
  只有完整、有来源的项目独立现金流才计算项目 IRR；公司股价隐含收益率不可冒充项目 IRR。
- 财务代理工作台可填写同币种同期间的经营利润、经营税、期初期末经营投入资本，
  分解 ROIC＝税后经营利润率×平均投入资本周转；另可输入明确增长及增量 ROIC 假设做
  独立 FCFF 对照。基期数据及情景需标注来源，缺失不以 ROE 或零代替；对照不替换现有股东现金主估值。
- 改参数后须点击“计算并更新全部图表”；未计算或失败时仍显示上次成功结果。

## 自动识别（A 股 / 港股）

- 不在内置 `COMPANIES` 里的 A 股/港股代码会走自动 provision：
  - A 股：Eastmoney 公司资料 → `EM2016` 行业 → 同行业板块成分股。
  - 港股：`RPT_HKF10_INFO_ORGPROFILE` → `INDUSTRY_TYPE` → 同行业港股列表 →
    批量行情按市值筛选，过滤 8xxxx 人民币柜台和微盘重复项。
- `600900` 长江电力：自动识别“公用事业-电力-水电”，同行包括华能水电、国投电力等。
- `00700` 腾讯控股：自动识别“互动媒体与服务”，同行包括百度、快手、哔哩哔哩。
- `00939` 建设银行：自动识别“综合性银行”，同行包括工行、农行、中行、招行、交行；
  港股银行没有主指标表时，用利润表/资产负债表/现金流推导 EPS/BVPS/DPS。
- 已识别但没有专用经营 driver 的行业保留原版明确标注的财务代理；行业本身无法识别时显式报错。
- 美股/新加坡/日本暂不支持任意代码自动识别；请使用内置代码，后续再扩展。
- 未知或不支持的代码会返回可读原因，不再显示进程退出码。

## A 股 ETF（指数基金）

- 支持任意 A 股 ETF 代码：沪市 `51/52/56/58` 开头、深市 `159` 开头，例如
  `510880`（红利ETF）、`512810`（军工ETF）、`510300`（沪深300ETF）、
  `159915`（创业板ETF）。
- ETF 不做个股同行比较，也不走企业财务/行业驱动模型；估值按跟踪指数的
  **7 个完整年度历史**做三情景：
  - 历史年度 ROE 的**最低 2 年平均、中间 3 年中位数、最高 2 年平均** × 留存率；
  - 低情景终值增长 1% 模拟 ROE 下行/估值缓慢压缩，中/高情景终值增长 2.5%；
  - PE/PB 按最低 2 年/中间 3 年/最高 2 年展示，仅作历史估值位置校验；
  - EPS0 = ETF 当前价 / 指数当前 PE；可分配利润 = EPS0 × 估算派息率；
    第 7 年后按 g=2.5% 永续增长；
  - 利润增长取 min(ROE×留存率, 历史 EPS 增长)；5%/7%/9% 买入价为可分配利润的折现值，无退出 PE/PB，也没有
    7 年退出目标价；
  - 报告同时展示 7 年年度 PE/PB/ROE/EPS，并把价格变化拆成 PE 变化（估值扩张/
    收缩）与 EPS 变化（利润改善/恶化），避免把估值扩张当成利润增长。
- 指数 PE/PB/ROE 历史来自韭圈儿 `index-data`（指数收盘/PE/PB/ROE 日度）；
  跟踪指数代码通过中证指数列表解析，非中证指数回退韭圈儿估值列表。
- 历史不足 7 个完整年度、或指数无 PE/PB 数据时，明确“ETF 指数估值数据不可用”，
  不回退企业 generic 模型，也不用单点当前 PE 猜价格。
- 企业 generic 对照（原 `--cross-check`）已停用；股票默认只保留业务驱动/财务代理模型。

## 增长质量与事件层

- 报告新增“增长质量与假设桥”、EPS bridge、并购/股本事件表。
- 7 年收入 CAGR 为正但最近 2 年/最新报告期同比为负时，基准增长降为 0%，
  不把历史 CAGR 直接外推。
- 利润率/FCF 转化率使用 7 年去极值均值；第 7 年后按 g=2.5% 永续增长，无退出 PE/PB。
- 增速统一由 growth_diagnostics 生成：行业 KPI 模型用经营驱动，无 KPI 的 statement 模型用近期+去极值锚；statement 不再自算历史分位。
- 油气把披露的探明储量、产量、资金衔接至报价日。预测期可编辑新增储量与每桶勘探预算；期后停止补储，按余额开采。综合油企的非上游现金及退出假设独立计算。
- 煤炭以储量、分部现金和一次性其他资产尾值估值。工作台保留每个情景的输入、来源与手工调整。
- 不再使用 growth/利润率/派息率/转化率/ROE 的硬 cap/floor 截断估值；原始值直接进入模型，异常值只做报告警告；净现金按有符号净债务加回股权价值。
- 事件文件位于 `engine/data/events/`；`600750.SS` 已登记江中饮片/精诚徽药事件。
- Agent 可把事件候选写成 JSON，再执行
  `python -m xborder events-import 600750.SS candidates.json` 导入并校验。
  导入默认按 event_id 合并到用户目录 `~/.cache/xborder-research/events`，不覆盖安装包种子；
  `--replace` 才整体替换，全部非法时非零退出且保留旧文件。
- 行情缓存 TTL 15 分钟，财报 1 天；`--refresh` 强制刷新，失败回退会标记 stale。
  UI 顶部会出现“数据过期/刷新失败”提示，并新增“刷新数据”按钮。

## 运行边界

- `/xborder/auth` 签发 5 分钟 HttpOnly HMAC cookie，作为 bootstrap/CSRF token；
  `/xborder/research` 接受有效 token 或浏览器同源请求，非浏览器脚本无 token 返回 401。
  真正的身份边界仍由 DSH 宿主负责。
- 报告有 Tier1 7 年毛利率/同行中位数；Tier2 覆盖煤炭、油气、保险、银行、核电：
  可切换指标折线图、项目表分页、来源/覆盖/口径提示。
- 五个行业用业务 KPI 驱动模型（价格/成本/COR/NIM/利用小时）做主估值；企业 generic
  对照已停用；其余 10 个标的用“收入增速/净利率/派息率”财务驱动代理，并在 UI/报告标注无行业 KPI；
  油气链显式包含产量、特别收益金、派息与终值。
- 核电三家统一为机组级投产表：601985/003816 按机组商运月份累计；
  000958 叠加资产置换、11.990 bn 股发行、配套融资、3.19 评估锚与 3.36 发行价。
- 同标的请求共享 in-flight 任务；每个请求独立退订，最后一个退订才取消 Python 子进程。
- 最多两个研究任务并发，超限返回 429。
- 投资比较统一按 `engine/data/valuation_fx.yaml` 固定折算人民币。行情缓存 15 分钟、财报 1 天；面板“刷新数据”强制刷新，失败回退会标记 stale。

## 依赖

插件包已内含 Python 引擎（`engine/`），不再依赖工作区绝对路径。运行前需要：

```bash
python --version                 # 3.10+
python -m pip install -r engine/requirements.txt
```

ETF 指数估值历史需要 `pandas`、`openpyxl`（中证指数代码列表，已写入
`engine/requirements.txt`）；股票报告不依赖这些库，缺少时 ETF 会明确返回
“指数估值数据不可用”。

数据缓存默认写到 `~/.cache/xborder-research`，不写进插件包。

## 私有 Git 分发 / 本地安装

通过私有 GitHub 仓库或本地 tarball 分发，不需要注册或登录 npm。
`private: true` 禁止将此包发布到 npm registry；GitHub 仓库可见性需单独设置为 Private。

```bash
cd packages/xborder             # 从 dsh-plugins 仓库根目录进入包
npm pack --dry-run               # 先检查打包内容
npm run pack                    # 生成 dist/dsh-xborder-1.2.1.tgz
```

- `npm pack` 生成的是可安装的 npm tarball，内含 `index.js`、`client.js`、`engine/`、
  locale、icon 和 README。
- 包名为 `dsh-xborder`，仅用于 Git 或本地安装。
- 私有源码位于 [dsh-plugins/packages/xborder](https://github.com/Saltflow/dsh-plugins/tree/main/packages/xborder)，访问者需具有仓库权限。
- DSH 安装目录应指向 `packages/xborder` 的绝对路径，或安装该包生成的 tarball；monorepo 根目录不是插件包。
- 本地开发 Python 环境为本包 `.venv`；运行仓库根目录测试时会自动选用它。原 standalone 不再作为安装、打包或测试根。

## 配置

`cordis.patch.yml` 的 `config`：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `engineDir` | 包内 `engine/` 的绝对路径（自动解析） | xborder Python 引擎目录（含 `xborder/` 包） |
| `cacheDir` | `~/.cache/xborder-research` | 运行时数据与缓存目录 |
| `pythonCommand` | `python` | 调用 Python 的命令 |
| `timeoutMs` | `300000` | 单次研究超时（毫秒） |

Host 通过 `/xborder/research` 接收 `POST {"symbol":"601088"}`，在临时目录运行：

```bash
python -m xborder report 601088 --out <tmp>/report.md --json <tmp>/bundle.json
```

业务驱动模型可由 CLI 覆盖或改用 10 年回看：

```bash
python -m xborder report 601088 --driver base.price_factor=1.0 --driver volume_growth=0.02
python -m xborder report 0883 --history-years 10
```

然后把 JSON 摘要和 Markdown 报告返回给面板。数据缓存、URL 与检索时间仍由
包内引擎维护在配置的缓存目录中。

## 文件

- `index.js` — Host 半：HTTP 路由、Python 进程、JSON/Markdown 解析，并把
  history/forecast/central/peerMetrics/heatmap 整理成图表数据。
- `client.js` — Client 半：侧栏入口、主面板、表单、结果卡片、5–6 张内联 SVG 图表、
  参数论证和完整报告预览。没有引入图表库，全部用 React + SVG 绘制。
- `cordis.patch.yml` — 插件行与配置。
- `locale/zh.json`、`locale/en.json` — 插件管理页的标题与描述。
- `icon.svg` — 侧栏与插件管理页图标。

## 边界

- 研究结果来自 `xborder_research` 引擎，模型输出不构成投资建议。
- 首次运行需要联网抓取公开数据；之后可离线走缓存。
- 面板只负责输入与呈现，不做自动交易、实时行情监控或定时任务。
- Host 端会校验代码格式，不接受任意命令注入；只调用固定的 Python 模块入口。

## 1.2.1 回滚边界

保留结构化财务接口、缓存、本地已整理 KPI 和原版 Python 估值。
每次研究不默认搜索年报、中报、季报或重组报告，不调用文本模型抽取。
保留 A/H 所选证券、发行人资料复用及行业分类修复；这不是自动重研最新主营。
已撤回 1.3.0 的整套报告研究和 20 类新模拟路径；不宣称其真实案例已通过。
开发新增行每累计 300 行必须向用户报告；删除行不限且不能抵消新增行。

## Codex 插件

要求 Python 及 `engine/requirements.txt` 中的依赖。交互工作台还需 Node.js 18 或更新版本。在本仓库运行：

```powershell
python -m pip install -r engine/requirements.txt
python scripts/build_codex_plugin.py
codex plugin marketplace add ./dist/codex-marketplace
codex plugin add xborder@saltflow-local
```

新对话中选择 **XBorder 跨市场投研**，例如输入「研究 00883.HK」或「打开 XBorder 估值工作台」。聊天交付 Markdown 和 JSON，工作台在本机浏览器提供三情景参数、逐年推导、图表和打印。用 `XBORDER_PYTHON` 指定工作台的 Python 解释器。工作台进程可用 Ctrl+C 关闭。

构建阶段下载并校验固定版本的 React 运行库。生成的 marketplace 目录可整体移动到其他机器安装，运行时从本地加载页面资产。重新构建时使用 `--out <新目录>`。市场资料按研究请求读取，已有 recipe 可离线重算。

本机双端调试可用 `python scripts/build_codex_plugin.py --dev --out dist/codex-dev` 生成绑定当前源码目录的 Codex 包，DSH 使用同一目录的 link 依赖。Python 改动在下次研究或重算时读取，前端修改后刷新页面，Host 修改后重启对应工作台。对外分发使用默认构建。
