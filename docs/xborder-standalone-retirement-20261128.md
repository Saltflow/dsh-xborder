# XBorder 本地收拢审计（2026-11-28）

**状态：内容审计、环境迁移和配置更新完成；已由验收方执行删除，旧路径不存在，删除后验证通过。**

权威仓库为 `<legacy-workspace>/dsh-plugins`，包为 `packages/xborder`；desktop profile 已链接此包，本轮没有改变链接。没有操作 GitHub 远端，也没有 push 或重启 DSH。

## 删除前内容审计

- 删除目标严格限定为 `<legacy-workspace>/dsh-xborder`。删除前目录不是 junction，递归枚举未发现其他 reparse point。
- standalone HEAD 为 `467219b`，相对 origin/main 有 4 个本地提交及大量未提交修改。对应四批功能在 monorepo 的 `df8eb91`、`22500fd`、`56130b0`、`60cf962` 中已有实现。
- standalone 的 141 个已跟踪/未忽略文件，全部与 monorepo 可达提交 `640a620` 的 `packages/xborder` 内容一致（允许 CRLF/LF 差异），包括未提交业务代码、数据、测试、脚本和配置。没有 standalone 独有的业务内容需要搬入。
- 对比审计前 monorepo HEAD `039072a`：115 个文件逐字节一致，26 个为 monorepo 后续报告/图表/保险修复。没有用旧副本覆盖新实现。
- [逐文件收据](xborder-standalone-retirement-20261128.json) 保存源 SHA256、已保留的 Git blob、审计前当前文件 SHA256、源 HEAD/本地提交/工作区状态。没有将 standalone 的 .git 或未提交文件另行导入为提交。
- 忽略内容另行分类：`.tmp` 的 119 个测试产物、`dist` 的 124 个构建产物、包内 HTTP cache 的 199 个文件、pytest/Ruff/字节码和 egg-info 均为可清理产物。没有发现忽略目录内额外业务脚本；`.venv` 单独迁移，用户级共享缓存和 DSH profile 备份不属于删除目标。

## Python 环境

已复制原 `.venv` 到 `packages/xborder/.venv`，用原 Anaconda 基础 Python 重建环境启动配置，保持 Python 3.12.7 和 system-site-packages；保留本地安装的包。

已修正 editable `.pth`、安装来源元数据及 pip/pip3/pip3.12 启动器。新进程确认 `sys.prefix` 为新 `.venv`，`xborder.__file__` 在新包 `engine` 下；非字节码文件不再引用旧目录。pip 和 pytest 可运行，`.venv` 被 Git 忽略且不打包。

第一次迁移检查在修改 .pth 的同一进程内进行，仍保留启动时读入的旧 sys.path，断言失败；新进程验证通过。该失败没有被静默忽略。迁移环境仍依赖 `<legacy-workspace>/user-home/anaconda3`，不是可跨机器分发的独立 Python。

## 配置与路径

根 README、包 README/PUBLISHING/package.json、AGENTS、proj4llm 和审计脚本已改用 monorepo 包根；repository.directory 为 `packages/xborder`，homepage/bugs 指向 dsh-plugins。包名、版本、private 和分发 files 列表保持不变。

旧诊断、修复、常量审计和首次迁移文档保留历史路径，但顶部明确标注已迁移；首次导入收据的源远端仍保留为历史来源。`audit_probes_20261112.py` 使用文件位置推导包根；它仍是历史诊断脚本，不保证旧业务假设在新模型上成立，本轮仅修正路径并检查语法。

## 已执行验证（均在旧目录仍存在时）

- 新环境删除前全量 pytest：570 passed。
- 根 `npm test`：exit 0，含 `npm run check`、pytest 570 passed、Node 44 passed；此次固定测试目录可用。
- 新环境 Ruff、`npm run pack:check`、`git diff --check`：通过。
- 实际 desktop DSH 进程的 `http://127.0.0.1:8490/xborder/research`：GET 返回 monorepo engineDir / pythonCommand=python；POST 01339 返回 ok=true、buyHKD=5.23704730087004、terminalMode=finite_explicit_zero，窗口 30 年、DPS/EPS 各情景 30 点、4 项贡献 reconciled=true；报告包含 30 年且不含 1×。
- desktop junction 仍指向 `<legacy-workspace>/dsh-plugins/packages/xborder`；profile 配置和备份未修改。
- 日志和真实响应保存在忽略目录 `packages/xborder/.tmp/standalone-retirement/`，不进入 Git。

## 删除执行与删除后验证

此前带有绝对路径、内容哈希、junction 和新环境检查的删除命令，在执行前被自动策略拒绝，仅返回 `blocked by policy`。该失败作为过程记录保留，没有改用其他工具绕过。随后验收方报告已核对精确路径的 resolve 结果并执行删除。

2026-11-28 收尾时独立确认 `<legacy-workspace>/dsh-xborder` 不存在；141 个文件的保留 blob 仍可在 monorepo 提交 `640a620` 中核对。没有新增业务代码或改变估值公式。

- 使用新 `packages/xborder/.venv` 执行根 `npm test`：exit 0，含 npm check、全量 pytest **570 passed**、Node **44 passed**。
- 新环境 Ruff、npm pack:check、git diff --check 均通过；`.venv` 继续被 ignore，包名/版本/private/files 清单未变。
- 删除后重新 GET/POST 实际 desktop Host `/xborder/research` 01339：ok=true，buyHKD=5.23704730087004，terminalMode=finite_explicit_zero；图表窗口 30 年，DPS/EPS 每情景各 30 点，贡献 4 项且 reconciled=true；报告含 30 年且无 1×。不是用离线夹具替代 Host 验证。
- profile junction 仍指向 monorepo 包，未改链接、profile 备份或 GitHub remote；未 push。
- 删除后日志：`.tmp/standalone-retirement/npm-test-after-delete.log`、`pack-after-delete.log`、`host-after-delete.json`、`host-checks-after-delete.json`。JSON 收据增补删除状态和验证摘要，原始逐文件哈希保持不变。
