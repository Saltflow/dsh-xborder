# DSH 插件统一维护迁移（2026-11-17）

> 历史记录：XBorder 于 2026-11-28 切换至 monorepo 维护，本地 standalone 已由验收方删除、旧路径不存在；当前源码/安装根为 `<legacy-workspace>/dsh-plugins/packages/xborder`，解释器为该包 `.venv/Scripts/python.exe`。下文“保留旧仓库/安装不变”描述的是首次导入当时的状态，当前情况见 [收拢记录](xborder-standalone-retirement-20261128.md)。Git 战况和 K 线旧安装目录不在此次退役范围。

## 范围与决策

用户确认先整合 XBorder、Git 战况看板、日 K 看板；小鲸鱼、桌宠和 QQ 机器人不在此次范围内。远端为私有仓库 `Saltflow/dsh-plugins`，各插件保持原包名、版本、文件清单和独立安装能力。

## 导入来源

- XBorder：原仓库 `Saltflow/dsh-xborder` 的 `main`，提交 `95bda4ba10915b9bf6e64d89657ac6c556a76de9`。先前功能分支已快进合入 main 并推送。使用不压缩的 git subtree 导入 `packages/xborder/`，全部已跟踪源码与原仓库逐字节一致。
- Git 战况：原本没有 Git 仓库；从现有本地目录导入 `packages/git-situation-board/`，8 个文件。
- 日 K 看板：原本没有 Git 仓库；导入 `packages/kline-board/`，9 个文件。
- 两个本地插件逐文件 SHA-256 收据见 [导入清单](import-provenance.json)。没有从已安装 node_modules 反向推断源码。

## 不变项

没有修改插件业务代码、默认配置或版本号；没有移动、删除旧源码。现有 profile 的目录链接、归档来源、启用状态不变。忽略的旧目录仍用于原安装；新开发以 packages 为准，二者不自动同步。

XBorder 的 Python 环境和缓存未迁入 Git；测试可临时通过 `XBORDER_TEST_PYTHON` 使用原仓库解释器。根目录工作区只提供维护检查，不是 DSH bundle，不应安装为插件。

## 验证要求与局限

- 校验全部导入源文件、历史可达性及三个包的独立 npm 打包文件清单。
- 根 `npm test` 跑全部入口语法检查，以及 XBorder Python / Node 回归测试。
- Git 战况和 K 线看板没有独立行为测试，本次只保证源码未变、语法有效及打包边界可用，不宣称实际界面验收。
- 此次不重新安装插件、不重启 DSH、不操作桌面、不触发 K 线抓取或模型调用。

## 本次执行结果

- 三个包的 JS 入口语法检查通过；XBorder Python **211 passed**、Node **9 passed**。
- 初次在新目录跑测试时发现测试入口未创建 `.tmp` 父目录，已修复根测试脚本初始化后重跑全部通过；未修改插件业务实现。
- 已实际生成三个独立归档并检查 tar 成员：Git 战况 8 文件、K 线 9 文件、XBorder 50 文件；没有夹带 node_modules、Git 数据、Python 环境或临时目录。
- XBorder 子目录 Git tree 与原提交完全相同，原提交保持为新 main 的祖先；两个本地插件的原目录和导入文件逐项 SHA-256 一致。
- 已检查现有两个 profile junction 仍指向原目录；原 XBorder 工作区保持干净。

## 后续使用

今后统一在本仓库提交和推送。需要让现有 DSH 使用新源码时，通过插件管理器显式安装对应 packages 子目录或新归档；这一步不属于本次仓库迁移。旧仓库保留，不改默认分支设置、不归档或删除。
