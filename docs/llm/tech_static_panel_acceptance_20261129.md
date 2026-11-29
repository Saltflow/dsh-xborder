# 第9轮：科技股静态面板截图验收

2026-11-29；起始main/HEAD `388caf54a9acd0def1d50bdc8ae2e8c87c9fab31`。包内起始干净，根`.acl-reports/`保留；不commit、不部署。

## 交付

- `.tmp/tech-panel-300308.html`：中际旭创，有价，隐含θ100.45%，7%基准参考价206.69元。
- `.tmp/tech-panel-300502.html`：新易盛，有价，隐含θ49.69%，7%基准参考价629.85元。
- `.tmp/tech-panel-688825.html`：长鑫科技，unavailable，保留现金消耗/融资锚缺口，不绘制不存在的价格。

读取`.tmp/tech-r8/reports/`现有JSON及Markdown，报价日2026-11-27；无联网取数或重算。只改client.js及静态渲染测试，计算代码、数据、包清单均未修改。
静态管线复用`tests/workbench.test.mjs::staticHtml`（原REIT序列化器），实际Page及快照共用TechPanel。HTML内含完整CSS、内联SVG和全部报告，无脚本或外部样式依赖；编辑、重算与按钮禁用，原生details仍可展开，表格/图表可横向滚动。

## 修正的呈现问题

- 科技业务驱动状态原先隐藏通用情景表；TechPanel明确展示结论、核心指标、两张价格/hurdle图、同行表、情景表、假设来源及完整报告。复用原Verdict、ValueChart、KpiLineChart、PeerComparison、ScenarioTable与Markdown渲染，没有增加财务计算。
- 隐含增长卡提示缩短为“你的假设 X% · g2联动”。价格区间的上/下界分行，基准参考价单列，避免三个数字挤在一行。
- KPI按宽度4/3/2列；表格正文和表头13px，表头加粗、金额/百分比与科技同行倍数统一两位小数，报价日期不折行。假设依据用原生details展开，保留原文。
- 窄屏下图表原先缩放成难读的小字，改为保留680px可读宽度，在图表自身区域横向滚动；表格同样独立滚动，不撑开页面。
- 展开完整报告发现长表撑宽整页，已使用报告专用内容/滚动容器修正。来源与报告没有截断或删除。
- unavailable保持独立缺口提示、已知指标与假设，不补价、不画空价格图。growth_unmodelled仍沿用第7轮独立状态面板。

## 自查与复现

Headless Edge实际验证三份页面×1440/1050/800/390px共12组：KPI列数4/3/2/2，表格最小字号13px，日期nowrap，卡片无溢出，整页无横向溢出。另将三份报告及来源全部展开，在390px复查，document宽375px，均未超出视口。
目视核查宽屏新易盛、1050px中际旭创、窄屏新易盛、800px长鑫，以及窄屏假设表截图；发现并修复上述图表缩字和展开报告溢出。截图及测量位于`.tmp/tech-r9/`，layout.json、expanded-layout.json、manifest.json保留尺寸、输入/输出SHA-256与对应数值。
首次Edge页面初始化超时；隔离临时profile并使用本地headless的`--no-sandbox`后完成验证，未改已安装浏览器profile。HTML本身不依赖这些启动参数，验收方可按自己的Edge命令截图。
Python全量1025通过，Node94通过；npm run check与npm run pack:check通过。原npm test仍遇旧`.tmp/pytest`清理权限错误；同一Python全量套件换`.tmp/tech-r9/full`通过，随后同一Node套件通过，原失败日志保留。
复现：设置`XBORDER_TEST_PYTHON`为包内`.venv/Scripts/python.exe`，设置`XBORDER_TECH_PREVIEW_DIR`为`.tmp/tech-r8/reports`的绝对路径，运行`node --test --test-name-pattern=technology tests/workbench.test.mjs`。不设置目录时仅生成合成测试快照。
这些是同组件的静态DOM快照与浏览器排版验收，不是已安装DSH插件的在线运行或部署验收；生成数据和截图不入Git、不入包。
