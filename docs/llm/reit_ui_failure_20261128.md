# REIT 面板白屏与错误语义修复

> 历史记录，路径已迁移。工作区及用户目录已泛化为占位符；原结论、日期、提交与证据引用保留。旧安装命令不作为当前指引；当前包根为 `<repo>/packages/xborder`。

本轮只改错误传递、依赖预检和渲染兜底；不放宽季度、现金、期限或估值门槛，未 commit。

| 情况 | 输出与处理 |
| --- | --- |
| 需要解析新 PDF，但 pypdf 或其导入依赖缺失 | `dependency_missing`，顶层 `status=error`，在下载 PDF 前退出；给出实际 `sys.executable` 和安装命令。有效的已提取页面缓存无需重新解析 PDF。 |
| 来源 403/429/超时 | `source_unavailable`，保留 URL、原错误和可取得的 HTTP 状态；全部季度取数失败时返回错误，不冒充无季度。 |
| 定向公告列表无季度报告 | `no_reports`，明确仅限本次列表及截至日期，不断言全历史无报告。 |
| 非 PDF、损坏 PDF、季度表解析失败或可供分配/YTD 字段均未解析 | `parse_failed`；标明来源或具体缺字段。 |
| 已成功解析，但没有满足既有完整季度条件的样本 | 保留 `status=unavailable`，增加 `error_code=sample_insufficient` 和可读 message；原 `code` 仍为证券代码，停止估值。 |
| Host 收到未知/缺字段的引擎输出 | `bundle_invalid` 错误 JSON，提示重启 DSH；子进程异常和清理失败不再吞掉响应。 |
| 前端收到缺少 summary.reit 或所需字段的旧响应 | 渲染中英文版本不匹配提示，不访问缺失字段、不白屏。 |

- CLI 错误同时写 stdout JSON、stderr 可读信息及指定的 `--json` / `--json-out` 文件。Host 保留错误 code、message 与 installation_hint，退出码非零时也读取结构化错误。
- 依赖错误不能被季度加载或调整桥的宽泛异常捕获吞掉；其他部分报告失败保留在 coverage.errors / data_errors 和 gaps，仍由原估值门槛决定可用性。
- 新增 11 项 Python 回归，包括 monkeypatch import 模拟缺 pypdf、禁止 PDF 下载/缓存写入、CLI JSON 安装提示、403/429/超时、解析失败、无报告与真实样本不足分流。
- Node **53 passed**，新增缺字段渲染、畸形 bundle JSON 及真实 Python 子进程错误传递测试。[日志](../../.tmp/reit-ui-fix-node.log)
- 原命令全量 pytest：**859 passed、68 errors**；错误均为原 `.tmp/pytest` 的 WinError 5，无断言失败，未换 basetemp。[日志](../../.tmp/reit-ui-fix-pytest.log)
- `npm run check`、`npm run pack:check` 通过；`npm test` 在 pytest 阶段受同一权限阻碍，Node 已独立全量通过。[日志](../../.tmp/reit-ui-fix-npm-test.log)
- 本轮使用离线输入及本地 Host/Python 测试，没有重新安装解释器依赖或重跑线上冷缓存研究。用户已完成 <python-install> 的 pypdf 安装与真实取数验证；重启 DSH 后的实际面板仍由验收方确认。
