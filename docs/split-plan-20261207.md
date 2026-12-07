# 本地拆分方案（2026-12-07）

状态：方案已获批准，第 2、3 步本地拆分与验证已完成。第 1–7 节保留原计划与当时基线，实际结果以第 8 节为准。

## 1. 范围与交付位置

- 源仓库：`E:\CodeBases\dsh-plugins`，保持全部现有文件、Git 引用、remote 和安装链接不变。
- XBorder 目标：`E:\CodeBases\dsh-xborder`，包内容提升至仓库根；面向未来公开源码，但 `private: true`，不发布 npm。本次不改变 GitHub 可见性。
- 工具包目标：`E:\CodeBases\dsh-toolkit`，包含两个独立 DSH bundle 和一个 skill。
- 本方案先写到 `dsh-toolkit/docs/split-plan-20261207.md`。这是为满足“原仓库任何文件不动”；不会写入源仓库的 `docs/`。
- 执行完成后，两边各保留此方案、实际结果与遗留项，并记录来源哈希；当前工具包目标仅是方案文档目录，不是已初始化的仓库。
- 不创建 GitHub 仓库、不 push、不配置或修改 remote、不移动/删除旧仓库、不迁移任何安装路径。

## 2. 已核对的基线

| 项目 | 当前事实 |
| --- | --- |
| 源分支 | `main` |
| 源 HEAD | `b162efde7de8bcae6c11914b55b35765dff5603b` |
| HEAD 可达提交 | 99 |
| 源 origin | `git@github.com:Saltflow/dsh-plugins.git`，仅只读核对 |
| XBorder 已跟踪文件 | 322 |
| Git 战况已跟踪文件 | 9 |
| K 线已跟踪文件 | 10 |
| XBorder tests 目录已跟踪文件 | 93（92 个 Python 文件含辅助文件、1 个 Node 测试文件；不是测试用例通过数） |
| 外部 Python | `E:\CodeBases\dsh-plugins\packages\xborder\.venv\Scripts\python.exe` 存在；依赖可用性待执行时验证 |
| skill 来源 | `C:\Users\one\.dsh\skills\codex-foreman\SKILL.md`，目录当前仅此文件 |
| skill SHA-256 | `8ca117dd0ae7e3b666a9018d027455d97a9167b84daeff21b5e3d3a63c177582` |
| 目标目录 | 读前均不存在；目前只创建工具包的方案目录 |

源仓库有 6 个未跟踪文件，均位于 `packages/xborder/codex-jobs/`。不移动、不提交、不作为源码导入；执行前重新核对状态和 HEAD，避免把并发修改误认为本次成果。源仓库已跟踪文件当前无修改。

当前源仓库最近三条提交：

```text
b162efd docs: 记录历史重写（移除个人研究文档与邮箱）
6a0e7e5 chore: 清理仓库剩余本机绝对路径
202ce01 chore: 整仓 MIT 授权与各包 README 补齐
```

## 3. 目录布局

```text
dsh-xborder/
  .git/                       # 仅包含选定的拆分历史，不配置 remote
  package.json                # dsh-xborder, private: true, 保持 files
  index.js / client.js / cordis.patch.yml / icon.svg / locale/
  engine/ / tests/ / codex/ / scripts/ / docs/
  AGENTS.md / LICENSE / README.md / PUBLISHING.md / .gitignore

dsh-toolkit/
  .git/                       # 两个看板历史及整合提交，不配置 remote
  git-situation-board/        # 原 packages/git-situation-board
  kline-board/                # 原 packages/kline-board
  skills/codex-foreman/SKILL.md
  scripts/check.mjs
  docs/split-plan-20261207.md
  docs/split-provenance-20261207.json
  docs/import-provenance.json / docs/DATA_NOTICE.md
  README.md / LICENSE / AGENTS.md / package.json / .gitignore
```

每个 bundle 仍独立安装。工具包根不是 DSH bundle；skill 不作为 npm workspace。

## 4. 历史保留方法与特殊处理

采用 `git subtree split`，不 squash。所有会写 Git 对象、索引或缓存的操作都在新目录内的隔离中间仓库执行，不在源仓库执行 subtree split，不创建源仓库 worktree。

中间仓库用 `git init` 和 `git fetch --no-tags <本地源路径> <已核验的HEAD>` 读取源历史，显式检出 `FETCH_HEAD`。此 fetch 仅从本地读取，不连接 GitHub，不增加 remote 配置。最终仓库同样初始化后只从中间仓库读取选定拆分分支，不复制整份 `.git`、reflog、旧备份或无关引用。

### XBorder

历史重写后的导入提交 `278ef7a90ee85a639fd180296f8fbfa49da0956e` 的第二父提交为 `be4b4bd77caa3c7dd5dd7c14bfa2316c74f93ab6`（其可达历史 24 个提交）。但提交消息中的 `git-subtree-split` 仍写着重写前的 `95bda4b...`，mainline trailer 也为旧值。不能直接依赖这些 trailer，更不能从旧备份或远端取回旧提交以“修复”拆分。

优先在中间仓库使用以下命令：

```powershell
git subtree split --prefix=packages/xborder --ignore-joins --onto=be4b4bd77caa3c7dd5dd7c14bfa2316c74f93ab6 -b split-xborder b162efde7de8bcae6c11914b55b35765dff5603b
```

已检查本机 git-subtree 实现：`--onto` 先登记已有的根目录历史，`--ignore-joins` 跳过当前这条自定义导入消息中的旧映射。此命令尚未运行，实际历史完整性必须核验，不能只凭参数宣称通过。

核验拆分 tip 的 tree 与源 `HEAD:packages/xborder` 相同，重写后的 24 个原始提交全部可达，导入后的包级内容变更均有对应历史。保留源码变更历史不意味着保留 monorepo 中仅修改其他包/根文档的提交，也不承诺拆分产生的提交与原 monorepo 哈希相同。

如果命令或历史验收失败，只在隔离副本中调查；记录失败原文，不把只导出当前文件当作完整历史。必要时改用经过评审的 filter-repo 路径方案，并处理早期 XBorder 位于仓库根的历史，不能仅按当前 packages 前缀过滤。

### 工具包

对两个看板分别执行 `git subtree split --prefix=packages/<包> -b split-<包> <源HEAD>`。在新工具包仓库创建根框架，再通过不带 `--squash` 的 `git subtree add --prefix=<包> <拆分提交>` 合入，保留两个看板的导入及后续历史。

两个看板最早没有独立 Git 仓库；保留原 `docs/import-provenance.json` 并新增本次 SHA-256 收据，区分历史导入收据与本次源码状态。原收据中的旧路径/旧哈希是历史记录，不伪改为新路径。

新建提交统一使用已清理的 `Saltflow <saltflow@users.noreply.github.com>` 身份（仅命令级设置，不改全局配置）。最终两个仓库分支均为 `main`，无 remote、无上游跟踪配置。

## 5. 文件修改清单

| 文件 | 计划修改 |
| --- | --- |
| XBorder package.json | 保留 name `dsh-xborder`、版本、private、exports、files、DSH API 配置；增加 check/test/pack:check；repository 使用未来目标 `git+https://github.com/Saltflow/dsh-xborder.git` 元数据占位，移除 directory；homepage/bugs 同步。URL 不表示已创建或验证远端。 |
| XBorder README.md / PUBLISHING.md | 安装、打包、Ruff、测试命令均从仓库根运行；移除当前维护路径中的 packages/xborder；更新本地文档相对链接；明确原 profile 仍指向旧目录，不能声称已迁移安装。 |
| XBorder AGENTS.md | 替换首条权威源码位置/standalone 已删除的现状说明；保留其他业务边界和禁止静默兜底要求，补充独立仓库验证命令。 |
| XBorder scripts | 从源根迁入 check.mjs/test-xborder.mjs 的必要逻辑；目录定位改为新根；不覆盖已有 scripts 的其他工具。 |
| XBorder .gitignore | 保留现有规则，补充 tgz、codex-jobs、生成数据及验证产物排除；不带入旧根看板忽略规则。 |
| Toolkit package.json | 根 name `dsh-toolkit`、version `0.0.0`、private true、MIT；workspaces 明确为 git-situation-board 与 kline-board；check/test/pack:check 仅覆盖两个包。 |
| 两个看板 package.json | 保留现有包名、版本、private、exports、files、DSH 配置；如补 repository 元数据，指向 toolkit 占位 URL 和各自目录，不产生 remote。 |
| 两个看板 README.md | 数据声明链接由 ../../docs/DATA_NOTICE.md 改为 ../docs/DATA_NOTICE.md；在线地址标注为未来目标或保留明确的历史来源，不能冒充可用新站点。 |
| Toolkit README.md / AGENTS.md | 描述 Git 战况、K 线、codex-foreman 三件套定位；独立安装方式、开发命令、安装路径未迁移及验收局限。 |
| Toolkit LICENSE | 复制当前源根 MIT LICENSE；保留两个包各自 LICENSE。 |
| Toolkit .gitignore | 排除依赖、环境、profile、凭据、缓存、行情、codex-jobs、tgz 和拆分中间产物；不能忽略根下两个权威包目录。 |
| 两边 docs | 带入必要 DATA_NOTICE 和历史来源文档，保留原有文档为历史记录；新增拆分收据及结果，修复相关相对链接。 |

不修改插件业务逻辑或 DSH API，因此无需更改宿主或执行桌面自动化。

## 6. Skill 复制

只复制 `C:\Users\one\.dsh\skills\codex-foreman` 的文件到 `dsh-toolkit/skills/codex-foreman/`，原目录不移动、不删除、不重写。先后比对文件集合与 SHA-256，清单记录来源、目标、哈希。

本次读取 SKILL.md 是为了检查待复制内容，不是调用其工作流。安装说明引用仓库相对路径，不修改 skill 正文。工具包根 MIT 按用户决定设置；不批量添加标头或改写 skill。

## 7. 验证与通过条件

### 保全及历史

- 操作前后记录源 HEAD、引用、remote 配置、git status，以及源已跟踪文件/6 个未跟踪文件和 skill 的文件哈希。用 `GIT_OPTIONAL_LOCKS=0` 运行后续只读 Git 状态检查，减少索引刷新写入。
- 不启动旧目录的测试，不清理旧缓存，不修改旧 profile；外部解释器只读取使用，测试工作目录和临时目录都在新仓库内。
- 两个新仓库 `git fsck --full`、`git log -3 --oneline`、源 tree 对比、历史祖先/映射验证、最终文件数、git status 与无 remote 检查。
- 检查全部最终可达历史的 author/committer 身份及已移除研究文档路径，防止 stale subtree 元数据重新接回清理前历史；不声称这是完整秘密扫描或公开发布审核。
- 打包文件清单与源基线对照，确认 LICENSE 存在且不包含凭据、依赖、环境、生成行情、研究缓存或 codex-jobs；保持原 package files 列表。

### XBorder

```powershell
$env:XBORDER_TEST_PYTHON = 'E:\CodeBases\dsh-plugins\packages\xborder\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
# cwd: E:\CodeBases\dsh-xborder
npm run check
npm test
npm run pack:check
```

新 `npm test` 创建本地 `.tmp` 后运行 `python -X utf8 -m pytest --basetemp=.tmp/pytest -o addopts= -q`（实际调用 XBORDER_TEST_PYTHON 指定解释器），再运行 `node --test tests/workbench.test.mjs`。记录 Python 与 Node 的实际通过、跳过、失败数及退出码；不引用旧验收数字。不发起研究、模型调用或线上数据验收。

### Toolkit

从新仓库根运行 `npm run check`、`npm test`、`npm run pack:check`；最后一个命令为 `npm pack --workspaces --dry-run --json`。检查四个 JS 入口语法、两个包的清单、patch 与 LICENSE，再核对 dry-run 中两个独立包各有 LICENSE。skill 以字节一致性验证。

两个看板没有独立行为测试，`npm test` 的语法/完整性检查不等于 UI 或真实 DSH 验收；不采集 K 线行情、不启动运行服务。

## 8. 执行结果（2026-12-07）

两个本地 Git 仓库已建立，分支均为 `main`，无 remote、无上游跟踪配置；维护修改和交付记录在各自仓库本地提交。未创建 GitHub 仓库、未 push、未删除旧仓库、未移动原 skill、未迁移安装链接。

### 执行前差异与取舍

方案初查为 6 个未跟踪文件，方案交付前为 7 个，本次执行前为 13 个，均在 `packages/xborder/codex-jobs/`。阅读 task、prompt、answer 和取证脚本后确认：属于另一项估值可信度、1–3 年回测与组合评价任务，包括任务说明、两轮会话输入输出、01088/00728 研究报告与快照、临时取证脚本和来源哈希，另有被忽略的日志及研究缓存。

它们是任务过程和研究产物，不是本次插件源码或分发依赖，全部排除并留在原处。来源固定为 `b162efde7de8bcae6c11914b55b35765dff5603b` 的提交树。后续核验时，另一任务已令未跟踪文件增至 18 个，`r2-out.jsonl` 内容也有变化；本次没有写入这些文件，不声称它们内容未变。

### 保全与历史

- 源仓库 356 个已跟踪文件的 SHA-256 全部与执行前一致；HEAD 和全部引用不变，`.git/HEAD`、`.git/index`、`.git/config` 字节哈希不变，源 remote 不变。
- 原 skill 与新副本 SHA-256 均为 `8ca117dd0ae7e3b666a9018d027455d97a9167b84daeff21b5e3d3a63c177582`，按字节一致，原文件保留。
- XBorder split tip：`1b33676969915be4c2813fecd9e3a2f4565cfd6e`。tree 与源 `HEAD:packages/xborder` 完全一致；拆分历史 91 个提交，重写后的原始 24 个提交全部可达，导入后 68 个包路径历史状态的树全部可对应。
- Git 战况 split tip：`ec53eaf0d6bf073e297658e7e75d19bac238b227`，覆盖 2 个包历史状态；K 线 split tip：`f7cb6a25d22879270a9b196b09f3fb9cfd1e622d`，覆盖 3 个状态。分别以不 squash 的 subtree 合入工具包，保留两个导入提交。
- 两边可达历史 author/committer 均为 `Saltflow <saltflow@users.noreply.github.com>`；六个已移除研究文档没有重新进入可达历史，`git fsck --full` 通过。这是限定检查，不称为完整公开发布审核。
- 各包 name、version、private、files、exports、DSH 配置保持原值，业务源码不变。XBorder 修改 6 个原有维护/文档文件，两个看板仅修改 README；其余为验证脚本、工具包框架、skill 副本和来源文档。
- 逐文件来源/目标 SHA-256 与历史树覆盖见 [本次收据](split-provenance-20261207.json)。[原导入收据](import-provenance.json) 按历史记录保留。

### 文件与验证

文件数按最终 Git 跟踪文件统计，排除 `.git`、环境、日志、测试产物和中间副本。

| 项目 | dsh-xborder | dsh-toolkit |
| --- | --- | --- |
| Git 跟踪文件 | 332 | 35 |
| 导入包原有文件 | 322 | 9 + 10 |
| npm 分发项 | 111，含 LICENSE | Git 战况 9、K 线 10，均含 LICENSE |
| npm run check | 通过，2 个 JS 入口及包资源 | 通过，4 个 JS 入口及两包资源 |
| npm test | Python 1419 passed；Node 124 passed，0 failed/0 skipped | 通过，仅语法/包完整性，无独立行为用例 |
| npm run pack:check | 通过 | 通过，两包分别 dry-run |
| 分发文件清单与源对比 | 完全一致 | 两包均完全一致 |
| 修改的入口文档相对链接 | 通过 | 通过 |

实际使用源解释器 `E:/CodeBases/dsh-plugins/packages/xborder/.venv/Scripts/python.exe`，测试 cwd 为新 `dsh-xborder`；设置 `PYTHONDONTWRITEBYTECODE=1`，pytest 的 `pythonpath = engine .` 指向新源码，未复制环境。Python 用时 50.62 秒，60 条 BeautifulSoup/lxml `strip_cdata` DeprecationWarning；Node 用时约 48.39 秒。

两边实际执行 `npm run check`、`npm test`、`npm run pack:check`。最终看板文档修正后重新打包预览，逐项断言包文件列表与源相同、包含 LICENSE、不夹带环境、依赖、缓存和任务产物。

### 修正记录与验收限制

- 相对链接核验发现看板 README 残留 `../../README.md`；修为 `../README.md`，同时移除已不适用的 XBorder 测试依赖说明。一次辅助写入产生 CRLF 差异，被 diff 检查发现，已恢复 LF 并通过 `git diff --check`。
- XBorder 数据目录 README 的数据声明链接也随根目录提升修正；历史迁移文档保留当时描述，不作为当前安装状态。
- 不涉及业务逻辑或 DSH API 修改，不新增静默兜底，不宣称完成业务模型审计。两个看板仅语法与打包验收；XBorder 是本地回归，未执行真实 DSH Host/UI 或实时研究验收。
- 原始验证日志在各新仓库 `.tmp/split-validation/`；中间仓库、拆分日志、源基线与综合核验结果在 toolkit 的 `.tmp/split-20261207/`。均被忽略，不提交、不打包。
- 新远端 URL 仅是 XBorder package.json 的未来目标元数据，占位不表示远端已创建或可用。最新提交以各自 `git log -3 --oneline` 为准，最终答复给出实际输出。

### 下一步需要用户做什么（未执行）

1. 确认 GitHub 归属账户/组织、仓库名称。拟用 `Saltflow/dsh-xborder` 和 `Saltflow/dsh-toolkit`；XBorder 按已定决定公开，toolkit 的可见性请另行指定。
2. 创建空仓库时不要自动添加 README、LICENSE 或 .gitignore。如果目标名称已有旧仓库，先核对远端历史，再决定复用或换名；不直接强推覆盖旧历史。
3. 完成本机 GitHub SSH/HTTPS 认证后，明确授权配置两个新仓库 remote 并 push；不需要把令牌发到聊天。本次没有执行这些动作。
4. 安装/profile 路径迁移可随后单独授权。XBorder 当前测试借用旧目录解释器，删除旧目录前应在新目录另建 `.venv` 并验证。

目标确认为空仓库且得到下一步授权后，才执行各自目录中的 `git remote add origin <已确认URL>`、`git push -u origin main`。这些是后续说明，不是本次已执行命令。
