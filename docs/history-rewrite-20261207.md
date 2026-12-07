# 本地 Git 历史重写记录（2026-12-07）

## 范围与结果

- 仓库：`E:\CodeBases\dsh-plugins`，分支：`main`。
- 开始前 `git status --porcelain` 输出为空；没有未提交修改。
- 从全部本地引用的历史中删除下面 6 个精确路径，并将所有提交的 author/committer 统一为 `Saltflow <saltflow@users.noreply.github.com>`。
- 保留全部 98 个提交，包括移除目标文件后可能产生的空提交；逐提交验证消息原始字节、author/committer 时间戳及其时区、父子拓扑和非目标文件的路径、模式、对象 ID 均未改变。
- 未执行 push、fetch、force 或远端写入；未修改已跟踪文件的现有内容。本记录为另行新增的交付文档，未提交。

```text
packages/xborder/docs/llm/portfolio_backtest_round2_20261129.md
packages/xborder/docs/llm/portfolio_backtest_round3_20261129.md
packages/xborder/docs/llm/design_validation_portfolio_20261129.md
packages/xborder/docs/llm/pit_validation_round4_20261130.md
packages/xborder/docs/llm/pit_validation_round5_20261130.md
packages/xborder/docs/llm/pit_validation_round6_20261130.md
```

## 备份与提交标识

- 完整备份：`E:\CodeBases\dsh-plugins\.tmp\pre-rewrite.bundle`（已被 Git 忽略，不应提交）。
- SHA-256：`b247c610f38570445063635645a4d074386817122265fcbe5ef7dbc6c928d211`。
- 旧 HEAD：`d31b877ae304e47009ae75c11c9e100259e6592b`。
- 新 HEAD：`6a0e7e5361f9146db37065fbfe8cde0d17146e38`。
- 新旧 HEAD 的 tree 均为：`b1d6667c4c730b0c2dc0a3890eb380aabf1f77dc`。
- 初始引用为 `refs/heads/main`、`refs/remotes/origin/main`，二者均指向旧 HEAD；重写后均指向新 HEAD。
- 本地 `origin/main` 随历史一起重写，不代表 GitHub 上的分支已更新；本地 ahead/behind 也不能据此证明与远端同步。origin URL 和 main 的跟踪配置保持原样。

备份命令：

```powershell
git bundle create .tmp/pre-rewrite.bundle --all
git bundle verify .tmp/pre-rewrite.bundle
Get-FileHash .tmp/pre-rewrite.bundle -Algorithm SHA256
```

校验输出：

```text
The bundle contains these 3 refs:
d31b877ae304e47009ae75c11c9e100259e6592b refs/heads/main
d31b877ae304e47009ae75c11c9e100259e6592b refs/remotes/origin/main
d31b877ae304e47009ae75c11c9e100259e6592b HEAD
The bundle records a complete history.
The bundle uses this hash algorithm: sha1
.tmp/pre-rewrite.bundle is okay
```

## 重写与清理命令

`git filter-repo --version` 确认该工具未安装，因此使用任务允许的 `git filter-branch`。未传入任何 force 参数，未使用提交裁剪或消息过滤器。

执行脚本：`.tmp/rewrite-history.py`；参数原文：`.tmp/rewrite-command.json`；完整重写输出：`.tmp/rewrite.log`。脚本通过 Python `subprocess` 参数数组调用，以下为等价 Git Bash 命令：

```sh
FILTER_BRANCH_SQUELCH_WARNING=1 git filter-branch \
  --env-filter 'export GIT_AUTHOR_NAME=Saltflow GIT_AUTHOR_EMAIL=saltflow@users.noreply.github.com GIT_COMMITTER_NAME=Saltflow GIT_COMMITTER_EMAIL=saltflow@users.noreply.github.com' \
  --index-filter 'git rm --cached --ignore-unmatch -- packages/xborder/docs/llm/portfolio_backtest_round2_20261129.md packages/xborder/docs/llm/portfolio_backtest_round3_20261129.md packages/xborder/docs/llm/design_validation_portfolio_20261129.md packages/xborder/docs/llm/pit_validation_round4_20261130.md packages/xborder/docs/llm/pit_validation_round5_20261130.md packages/xborder/docs/llm/pit_validation_round6_20261130.md' \
  -- --all
```

逐提交校验通过后，清理命令如下（PowerShell；实际执行时逐步检查退出码）：

```powershell
$originalRefs = @(git for-each-ref --format='%(refname)' refs/original)
foreach ($ref in $originalRefs) { git update-ref -d $ref }
git reflog expire --expire=now --all
git gc --prune=now
git fsck --full --no-reflogs
```

## 验证输出

| 检查 | 结果 |
| --- | --- |
| `git log --all --oneline -- <上述全部 6 个路径>` | 空输出 |
| `git log --all --format='%ae\|%ce'` 去重 | 仅 `saltflow@users.noreply.github.com\|saltflow@users.noreply.github.com` |
| `git log --all --format='%an <%ae>\|%cn <%ce>'` 去重 | 仅 `Saltflow <saltflow@users.noreply.github.com>\|Saltflow <saltflow@users.noreply.github.com>` |
| `git diff --stat <旧HEAD> <新HEAD>`（清理前） | 空输出；6 个文件在旧 HEAD 中已不存在 |
| 全部提交的消息、两个时间戳、拓扑、排除 6 路径后的完整文件树 | 98/98 通过 |
| `git for-each-ref refs/original` | 空输出 |
| `git reflog show --all` | 空输出 |
| `git cat-file -e <旧HEAD>`（GC 后） | 退出码 1，旧 HEAD 已不在本仓库对象库中 |
| `git fsck --full --no-reflogs` | 退出码 0，空输出 |
| `git diff --exit-code`、`git diff --cached --exit-code` | 均为退出码 0 |

旧历史快照、提交映射、验证摘要分别在 `.tmp/pre-rewrite-snapshot.json`、`.tmp/rewrite-commit-map.json`、`.tmp/rewrite-verification.json`；它们是本地审计辅助文件，不提交到仓库。

## 测试

Python 使用现有 `packages/xborder/.venv/Scripts/python.exe`，Python 版本为 `3.12.7`，pytest 版本为 `7.4.4`；该环境原有配置允许使用 system site-packages，没有安装或更改依赖。

```powershell
$env:XBORDER_TEST_PYTHON = (Resolve-Path packages/xborder/.venv/Scripts/python.exe).Path
npm.cmd run check
npm.cmd test
npm.cmd run pack:check
```

- `npm run check`：通过，退出码 0；检查全部 3 个包。
- `npm test`：通过，退出码 0；Python **1419 passed**（99.34 秒），Node **124 passed / 0 failed / 0 skipped**（40.30 秒）。Python 产生 60 条 BeautifulSoup/lxml `strip_cdata` 参数弃用警告，没有失败。
- `npm run pack:check`：通过，退出码 0；仅 dry-run，未发布包。
- 完整输出：`.tmp/history-rewrite-check.log`、`.tmp/history-rewrite-test.log`、`.tmp/history-rewrite-pack.log`。
- board 插件检查只证明语法及包完整性，不代表 DSH 运行时或 UI 验收；离线 Python/Node 测试不代表真实市场资料验收。本次没有改变业务逻辑或引入静默兜底。

测试摘要原文：

```text
1419 passed, 60 warnings in 99.34s (0:01:39)
# tests 124
# suites 0
# pass 124
# fail 0
# cancelled 0
# skipped 0
# todo 0
# duration_ms 40304.6633
```

## 保留风险与边界

- 本次只完成本地历史重写。GitHub 远端、fork、他人的克隆、服务端缓存及可能存在的 PR 引用仍可能保留旧历史；没有执行远端删除或推送，也未重新验证远端可见性。
- 备份 bundle 故意保留原始文档和原始身份信息。它与本地审计辅助文件仍需作为私有恢复资料保管，不能作为已脱敏资料分享或提交。
- 身份替换范围为 commit author/committer；提交消息和其他文件内容按要求原样保留，因此不能将此次操作视为对全部文本、文件名、历史别名或副本的全面隐私扫描。
- 旧提交 SHA 全部由本地映射核对；已有文档中的旧 SHA 或外部引用未改写，可借助备份和映射追溯。
- 既有 ignored 根目录、安装 profile 路径、环境及缓存均未进行迁移或删除。
- 最终只应新增本交付文档为未跟踪文件；没有额外创建文档提交。
