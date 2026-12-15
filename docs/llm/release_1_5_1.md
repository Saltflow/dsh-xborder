# XBorder 1.5.1 发布检查

2026-12-12，基于 `Saltflow/dsh-plugins` 的 `main@3004ecb` 与包内尚未提交的导出、REIT 改动准备。唯一打包目录为 `packages/xborder`。沿用 `dsh-xborder`、`private: true` 和原有 `files` 清单，未发布 npm。

## 调用与升级

- 股票、A 股 ETF 和公募 REIT 可通过 `python -m xborder export` 或 `xborder.export.export` 导出。依赖清单与 Python 项目均声明 `jsonschema[format]>=4.23,<5`。校验失败时不交付新目录。
- 每次使用新的目标目录。调用方核对退出码、回执的 `published`、`status` 和 `warnings` 后再读快照。完整报告和原始 JSON 可能包含本机缓存路径，外发前须检查。当前契约不支持自定义配方或股票的 `statement_proxy`、`core_estimate` 口径。
- 本版运行时为 1.5.1，协议仍为 `xborder.export/1`。[实施记录](../export-interface-v1-implementation.md)中的 1.5.0 实跑及 1.4.0 固定样例保留原版本。契约、来源收据、九件样例和测试留在源码树，归档通过 Python 模块提供校验资源。
- 公募 REIT 报价优先东方财富。使用 Yahoo 备源、刷新失败后沿用缓存或拒绝旧价时，核对报告提示、原始报价证据及导出回执。按北京时间检查观察日，拒绝未来、超过四个自然日或同一时刻相互冲突的报价。无可用报价时暂停现价相关计算。
- 报告主口径优先年化可供分配率，注明四季披露或年化估算。不可用时说明原因，有预测才列示未来 12 个月条件估算。两者皆缺时不提供主口径。历史实派单列，观察区间实派不年化。
- 工作区股票与 REIT 计算指纹分别为 `5ee31be4ef5ed60f`、`92259abd6fbf3dcf`。旧 REIT 快照若指纹不符，须重新生成。勿改写历史版本或指纹。

## 验证范围

从仓库根运行 [PUBLISHING.md](../../PUBLISHING.md) 中的检查，在包目录运行 `npm run pack`。设置 `XBORDER_TEST_TARBALL` 指向实际归档可单独运行 `tests/test_export_pack.py`，验证解包后的模块导入、离线导出与缺依赖拒绝行为。

本轮使用固定样例和受控响应，未重跑实时行情、DSH 桌面或 TEK 集成。其他两个插件只检查语法和打包完整性。

## 本地候选包检查记录

Windows、Python 3.12.7、Node 22.17.0、npm 10.9.2。以下结果仅对应本次工作区。

| 检查 | 结果 |
| --- | --- |
| `npm run check`、`npm run pack:check`、`git diff --check` | 通过 |
| `npm test` | Python 2,192 项通过，92 条第三方弃用警告。Node 135 项通过 |
| 指定实际归档复跑 `test_export_*.py` 和 `test_reit_*.py` | 645 项通过，含解包隔离测试。与全量测试重叠 |
| Ruff 0.16.8 | **未通过**。完整包基线 670 条，当前 682 条。按文件、规则和消息比较，增量为 9 个导出测试文件的 9 条及 `test_reit_quotes.py` 的 3 条 I001 导入排序提示。未自动修复或修改规则 |

`dist/dsh-xborder-1.5.1.tgz` 共 623,783 字节，SHA-256 为 `f29c6736676c1b621a1ea5c16fd93111e04488938d0061a93cff685fc91d406f`。129 个文件逐字节匹配工作区，归档完整性摘要与预检一致。未发现测试、缓存目录、虚拟环境、任务记录、个人研究配置或常见本机私密路径。保留手工研究数据的权利说明。

同目录的 `.tgz.sha256`、`.files.sha256` 和 `.sources.sha256` 分别记录整包、包内文件和本轮源码变更范围。源码清单按仓库根相对路径记录工作区字节，排除原有两份 Git 配置删除及六份个人研究记录。Git 换行规范化后应重新核验归档摘要。
