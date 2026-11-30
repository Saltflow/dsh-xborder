# A01 / A04 与提示条交付记录

范围：仅 A01、A04 和统一提示条。依据 `silent_fallback_audit_20261130.md` 与包内 `AGENTS.md`。权威源码为 `packages/xborder`；基线分支 main，HEAD `d15da0c2a8af5422a644d845b1562fde0d0101c0`。未提交、未发布、未迁移安装路径；没有修改 DSH 注册 API。

## 行为与验收契约

| 项目 | 触发条件及动作 | 可见说明与影响 | 拒绝边界 |
|---|---|---|---|
| A01 | 文本源刷新失败，或强刷处于离线模式；使用允许的缓存 | “来源刷新失败，使用 X 抓取的缓存”或“强刷请求处于离线模式，未执行刷新”；说明相关资料及依赖该源的估值沿用该次来源 | 仅接受时间可核验且在现有正数 TTL 内的文本缓存；过期、未来日期、缺日期/TTL、禁止替代或无缓存则停止取数。不新增过期容忍期限 |
| A04 | 近期或长期收入增长锚缺失；不再补零或拿近期值替代长期值 | “缺少近期/长期收入增长锚；已暂停依赖增长锚的估价，未按零增长估算”；缺失值保留 null，估价为空 | 普通非金融研究入口在缺锚时停止估价，覆盖参数之前即拒绝；旧通用 evaluate 也拒绝。金融模型不依赖收入时保留不适用，实测 0 仍为 0 |
| 提示条 | 统一消费 JSON `caveats` | 黄色背景、深色字与边框，前三项可见、其余 details 折叠；每项含动作、影响、来源和日期；打印 CSS 展开明细 | 空数组不展示；内容转义；请求失败清除上次成功结果，不能继续显示旧价格 |

JSON 每项含 `code / severity / user_text / action / affected / source / as_of`，并提供 `status / reason / original_input / replacement_input`。A01 的 replacement_input 保留本次请求回执，包括 URL、参数、抓取日、hash、stale、refresh_failed 与 refresh_reason。抓取日不冒充财报披露日或行情观察日。A04 保留近期/长期原始锚；replacement_input=null，日期为输入收入历史的最新期末，外部来源未核实则明说，原 source_notes 同时保留。

A01 修复所有文本成功返回路径的来源记录：正常缓存、强刷离线、网络成功、网络失败后使用缓存。混合 JSON/文本请求不会漏掉文本回执。只消费明确 from_cache 的已使用来源回执生成缓存提示，不把磁盘历史清单误称为本次使用。JSON 请求的原有过期政策未在本轮改动。

普通 ReportBundle、CLI JSON、普通/ETF/科技报告、Host summary 与面板采用相同 caveats；REIT 独立计算出口也从 input sources 生成同一格式，并传到独立报告/面板。工作台快照保留字段，依赖指纹纳入 caveats，避免新旧披露代码混用。A04 的短历史提前返回也携带缺失诊断及提示。

## 测试及证据

- `tests/test_caveats.py`：混合请求、成功回执、TTL 内刷新失败、强刷离线、过期/未来/缺日期/缺 TTL/禁止替代/无缓存拒绝；实测零增长、近期缺失、长期缺失及两者缺失；普通 pipeline 与 REIT 的 JSON/报告一致；折叠与 HTML 转义。
- `tests/workbench.test.mjs`：Host 字段原样传播、缺估价显示空值、前三项及折叠、报告组件从 JSON 渲染、黄色与打印样式、失败刷新清除旧价格。既有测试中的“缺增长补零”和“过期文本仍成功”预期更新为明确拒绝。
- 最终全量 pytest：`1164 passed, 60 warnings`。命令 `.venv/Scripts/python.exe -X utf8 -m pytest --basetemp=.tmp/pytest-caveats-delivery -o addopts= -q`；警告来自既有 BeautifulSoup/lxml 弃用提示。日志 `.tmp/caveat-pytest-delivery.log`。
- 中间针对性复核 `104 passed`；最终又完整验证打印区域调整及拒绝时不允许复用旧模型的补充断言。
- Node 全量：`96 passed`，见 `.tmp/caveat-node-delivery.log`；使用包内 `.venv`。提示条位于各面板实际打印区域内，beforeprint 展开明细，afterprint 恢复折叠。
- `npm --prefix ../.. run check`、`npm --prefix ../.. run pack:check` 通过。npm 缓存指向包内 `.tmp/npm-caveat-cache`；包仍 private，名称/分发清单未变。
- 标准 `npm test` 未通过：既有 `.tmp/pytest` 访问被拒，首次结果另有两项旧行为断言失败；断言已随新契约更新，新的全量运行通过。保留原日志 `.tmp/caveat-npm-test.log`。尝试保留式改名旧目录也被权限拒绝，未删除、未修改 ACL，不能把替代临时目录运行说成标准入口已通过。

## 静态快照与边界

`.tmp/caveat-banner.html`：实际客户端 CaveatBanner 与引擎报告 banner 渲染同一份四项合成 caveats；用例明确标注非真实研究。生成输入及脚本为 `.tmp/caveat-preview.json`、`.tmp/make-caveat-preview.py`、`.tmp/make-caveat-preview.mjs`。CSS 包含打印时深色边框和展开明细。

无头 Edge 未产生截图；浏览器工具返回 `The browser access host is unavailable`。因此仅完成组件/HTML/CSS 结构检查，未完成实际浏览器肉眼排版、折叠交互或打印验收；没有实盘、实时资料源或安装后的 DSH UI 验收。

本轮静默兜底复查：A01 文本源替代有回执、日期、原因及可见提示，门槛不足即拒绝；A04 缺失不再补零，原实测零不变；新请求失败清除旧结果。A02/A03/A05/A06 与审计其他存量问题仍待处理，未宣称已修复，也不把本轮离线测试解释为全库无静默兜底。
