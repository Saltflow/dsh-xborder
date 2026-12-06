# XBorder 源码分发与本地安装

源码统一在 [Saltflow/dsh-plugins](https://github.com/Saltflow/dsh-plugins) 的 `packages/xborder`。
包名仍为 `dsh-xborder`，保留 `private: true`，不发布 npm。源码公开范围仅限 XBorder；不表示 monorepo 其他包开放，也不改变远端仓库可见性。

## 1. 克隆与定位包

```powershell
git clone git@github.com:Saltflow/dsh-plugins.git
cd dsh-plugins/packages/xborder
```

DSH 应安装此包的绝对目录 `<abs-path-to-xborder>`；
monorepo 根目录不是 bundle。不要直接把 monorepo Git URL 当作 XBorder npm 包安装。
需要固定版本时，在仓库中检出目标提交，再进入 `packages/xborder` 打包。

在包目录运行 PowerShell `(Get-Location).Path` 或 POSIX shell `pwd -P` 取得绝对目录，
替换下方 `<abs-path-to-xborder>`（含空格时保留引号）。占位符不是可直接执行的路径。
若仅取得独立 XBorder 源码，直接进入其包含 `package.json` 的根目录；无需其他插件。

## 2. 本地 npm tarball

从包目录运行：

```powershell
npm pack --dry-run
npm run pack
```

当前产物为 `dist/dsh-xborder-1.4.0.tgz`，版本随 package.json。
归档包含 Host/Client、Python 引擎、locale、icon 和包文档；分发清单由 `files` 字段限定。

```text
plugin_manager install_bundle "<abs-path-to-xborder>"
# 或安装已检查的归档
plugin_manager install_bundle "<abs-path-to-xborder>/dist/dsh-xborder-1.4.0.tgz"
```

不要在 DSH profile 手工运行包管理器覆盖其他依赖。现有 desktop profile 已链接到 monorepo 包；
本地 standalone 退役不改变该链接，也不删除 GitHub 原远端仓库。

## 3. Python 环境与检查

本地开发使用包内 `.venv`（不入 Git、不打包）。需要新建时，在包目录运行：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r engine/requirements.txt pytest ruff
```

然后从 monorepo 根目录执行：

```powershell
npm run check
npm test
packages/xborder/.venv/Scripts/python.exe -m ruff check packages/xborder/engine/xborder packages/xborder/tests
npm run pack:check
git diff --check
```

根测试脚本自动选择 `packages/xborder/.venv`；`XBORDER_TEST_PYTHON` 可显式指定其他解释器。
Windows 本地环境仍依赖原基础 Python，不能作为可移植运行时分发。
运行缓存默认位于 `~/.cache/xborder-research`，不属于安装归档；`engineDir` 默认取包内 `engine/`。
内容审计、环境迁移和真实 Host 验证见 [收拢记录](../../docs/xborder-standalone-retirement-20261128.md)。
