# 日K蜡烛图看板（kline-board）

一个 DeepSeek Harness 插件：在侧边栏加一个「日K看板」入口，面板里给每个监控标的画一张日K蜡烛图（含成交量、MA5/MA20、悬停十字光标与数值读数）。

- 监控标的：读项目 `config/config.yaml` 的 `stocks` 列表（原样保留 `'00700'`、`BRK.B` 这类代码）。
- K线数据：读项目数据接口落盘的 `cache/data/<code>.csv`（由 `src/data/data_source.py` 写入），不联网、秒开。
- 重新抓取：面板右上「重新抓取」调用 `sync_kline.py`，它用项目自己的 `DataSource.fetch_stock_data()` 拉数据并回写缓存，全程不绕过项目数据层。

## 安装

本包由 DSH Toolkit 迁入，包名仍为 `@local/kline-board`。目录安装请选择 `dsh-xborder/kline-board`，不要选外层投研插件目录。升级已有链接时，仅替换看板的源目录并保留数据项目配置。也可在本目录运行 `npm pack` 单独打包。

插件放在项目仓库之外，通过 `plugin_manager` 以本地目录安装：

```
install_bundle  target = <此目录绝对路径>
```

安装后在 Harness 的插件页可见，侧边栏出现图表图标；点图标即打开看板。

## 使用

1. 按下方配置将 `projectRoot` 指向含 `config/config.yaml` 的数据项目，确认该项目具备 `src/data/data_source.py` 与所需 Python 依赖。
2. 在侧边栏打开「日K看板」，查看监控标的的日K、成交量、MA5/MA20；可切换 30/60/120/250 根范围并悬停查看读数。
3. 查看缓存路径与滞后天数；需要更新或缺少缓存时点击「重新抓取」。该操作通过外部项目的 DataSource 联网更新缓存，需要配置可用的 `pythonCommand` 并启用 `refreshEnabled`。

## 配置

行 id `kline-board` 的 `config`（都在 `cordis.patch.yml` 里，全部可省略）：

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `projectRoot` | 从本包位置向上查找 | 项目根目录（含 `config/config.yaml`）。插件不在项目里时**必须**填。 |
| `configPath` | 由 `projectRoot` 推出 | 直接指定配置文件，优先于 `projectRoot`。 |
| `symbols` | 读 `config.yaml` 的 `stocks` | 临时覆盖监控标的。 |
| `maxDays` | `250` | 每只标的给前端的最大K线根数（面板可切 30/60/120/250）。 |
| `refreshEnabled` | `true` | 是否允许面板触发抓取。 |
| `pythonCommand` | `python` | 抓取用的解释器。 |
| `fetchDays` | `400` | 抓取请求的日历天数。 |
| `timeoutMs` | `900000` | 单次抓取超时（15 分钟）。 |

## Host 路由

| 路由 | 说明 |
| --- | --- |
| `GET /kline-board/board` | 看板全量数据：标的列表 + 每只标的的紧凑K线元组 `[date, open, high, low, close, volume]`、名称、最新收盘、涨跌幅、滞后天数。 |
| `GET /kline-board/refresh` | 当前抓取任务状态（`idle` / `running` / `done` / `error`）。 |
| `POST /kline-board/refresh` | 启动一次抓取；单飞（已在跑返回 409），进度按行回传。 |

跨站请求按 `Origin` 拒绝（同源或桌面 IPC 桥放行）。

## 数据说明

- 蜡烛图红涨绿跌（A股/港股习惯）。
- 价格直接读取数据项目的 CSV，复权口径由数据项目决定。涨跌幅按相邻两条收盘价计算，首条涨跌幅和缺失的成交量为 `null`，界面显示「—」。
- 若某只标的没有缓存，卡片会显示「本地无K线缓存」并提示点「重新抓取」。
- 每张图标明缓存截止日和自然日滞后。头部日期取能展示的图表中最晚的一天。缓存时间不代表交易所已收盘。
- 刷新要求外部 `DataSource.cache_dir` 指向行情 CSV 所在目录。返回非空数据且对应文件修改时间变化才能确认写入。若刷新失败或无法确认写入，当前宿主会话暂停展示受影响图表，提示原因和缓存日期，不显示旧价格或均线。重新抓取成功后恢复展示。宿主重启后按本地缓存重新读取。
- 可在 `charts[]` 检查 `csvPath`、`lastDate`、`stale`、`error` 和 `message`。失败时不返回该图的 `candles` 或 `lastClose`，日期不可核实时显示未知。刷新任务明细在 `refresh.failed`。日期无效、展示窗口内交易日重复、代码冲突或开高低收异常时拒绝绘图。仅影响看板接口和面板，不接入投研报告。

## 卸载

`plugin_manager` 里移除该 bundle 即可；插件不写项目状态，抓取只更新项目自己的 `cache/data/`。

## 测试

在 dsh-xborder 根目录运行：

```powershell
npm run check
npm test
npm run pack:check
```

看板离线测试使用 Node.js、Python 和 PyYAML，可从仓库根目录运行 `node --test tests/kline-board.test.mjs`。全仓测试还需要 XBorder 的 Python 环境，见[安装说明](../PUBLISHING.md)。

离线测试不覆盖真实外部行情接口、联网抓取或 DSH 桌面运行。

## 许可证与数据边界

自有源码及原创文档采用 [MIT 许可证](LICENSE)，Copyright (c) 2026 Saltflow。本包保持 `private: true`，不发布 npm。第三方行情、商标和依赖各有授权要求，详见[数据声明](https://github.com/Saltflow/dsh-xborder/blob/main/docs/DATA_NOTICE.md)。行情可能延迟、缺失或有误，仅供参考，不构成投资建议。
