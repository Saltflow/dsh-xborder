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
4. 点击“开始研究”，等待 20–60 秒；后续会走本地缓存。
5. 面板会显示：
   - 当前价 / 7% 买入价 / 5% 卖出价 / 当前价 IRR；
   - 是否满足 7% hurdle，以及还需下跌多少或安全边际；
   - 股价 vs 滚动估值中枢 vs 5%/7%/9% hurdle；
   - ROE（或 EPS/FCF）历史 + 三情景预测；
   - 金融股的 BVPS/DPS 历史 + 预测；
   - 过去 7 年 TSR 拆解（增长 / 股息 / 估值变化）；
   - 同行散点（增长 vs 估值，点大小 = ROE）；
   - 终值倍数 × 正常化 ROE/利润率 的 7% 买入价热力图；
   - 可展开的参数论证和完整 Markdown 报告。

图表控制：可切换基准/悲观/乐观、三情景/仅选中、含预测/仅历史，
以及同行市场（全部/A/H/US/SG/JP）。情景与时间范围只影响预测图；同行市场只影响同行对比表/散点；
价格图始终是历史价格与当前 hurdle。所有图表数据同时写入 Markdown 报告第 9 节。

## 自动识别（A 股 / 港股）

- 不在内置 `COMPANIES` 里的 A 股/港股代码会走自动 provision：
  - A 股：Eastmoney 公司资料 → `EM2016` 行业 → 同行业板块成分股。
  - 港股：`RPT_HKF10_INFO_ORGPROFILE` → `INDUSTRY_TYPE` → 同行业港股列表 →
    批量行情按市值筛选，过滤 8xxxx 人民币柜台和微盘重复项。
- `600900` 长江电力：自动识别“公用事业-电力-水电”，同行包括华能水电、国投电力等。
- `00700` 腾讯控股：自动识别“互动媒体与服务”，同行包括百度、快手、哔哩哔哩。
- `00939` 建设银行：自动识别“综合性银行”，同行包括工行、农行、中行、招行、交行；
  港股银行没有主指标表时，用利润表/资产负债表/现金流推导 EPS/BVPS/DPS。
- 行业不属于三大专属模型时使用**通用经营模型**，并在报告中明确标注解释力边界。
- 美股/新加坡/日本暂不支持任意代码自动识别；请使用内置代码，后续再扩展。
- 未知或不支持的代码会返回可读原因，不再显示进程退出码。

## 增长质量与事件层

- 报告新增“增长质量与假设桥”、EPS bridge、并购/股本事件表。
- 7 年收入 CAGR 为正但最近 2 年/最新报告期同比为负时，基准增长降为 0%，
  不把历史 CAGR 直接外推。
- 利润率/FCF 转化率使用 7 年去极值均值；终值 PE 与增长锚做一致性约束。
- 事件文件位于 `engine/data/events/`；`600750.SS` 已登记江中饮片/精诚徽药事件。
- Agent 可把事件候选写成 JSON，再执行
  `python -m xborder events-import 600750.SS candidates.json` 导入并校验。

## 依赖

插件包已内含 Python 引擎（`engine/`），不再依赖工作区绝对路径。运行前需要：

```bash
python --version                 # 3.10+
python -m pip install -r engine/requirements.txt
```

数据缓存默认写到 `~/.cache/xborder-research`，不写进插件包。

## 私有 Git 分发 / 本地安装

通过私有 GitHub 仓库或本地 tarball 分发，不需要注册或登录 npm。
`private: true` 禁止将此包发布到 npm registry；GitHub 仓库可见性需单独设置为 Private。

```bash
cd dsh-xborder
npm pack --dry-run               # 先检查打包内容
npm run pack                    # 生成 dist/dsh-xborder-1.2.0.tgz
```

- `npm pack` 生成的是可安装的 npm tarball，内含 `index.js`、`client.js`、`engine/`、
  locale、icon 和 README。
- 包名为 `dsh-xborder`，仅用于 Git 或本地安装。
- 目标私有源码仓库：<https://github.com/Saltflow/dsh-xborder>，访问者需具有 GitHub 仓库权限。
- 也可以把整个 `dsh-xborder/` 目录压缩为 zip 分发；解压后直接用
  `plugin_manager install_bundle` 指向该目录。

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
