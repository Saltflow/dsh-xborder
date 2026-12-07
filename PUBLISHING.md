# XBorder 源码分发与本地安装

本仓库根目录是独立 XBorder bundle。包名 `dsh-xborder`，保持 `private: true`，不发布 npm。
package.json 的 GitHub URL 是未来目标占位；本次只拆分本地仓库，不代表远端已经建立或公开。

## 1. 定位包

进入本仓库根目录，在 PowerShell 运行 `(Get-Location).Path` 或 POSIX shell 运行 `pwd -P` 获取绝对路径；替换下文 `<abs-path-to-xborder>`。
需要固定版本时，在本仓库检出目标提交后打包。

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
本次本地拆分不改变该链接，不自动安装新目录。

## 3. Python 环境与检查

本地开发使用包内 `.venv`（不入 Git、不打包）。需要新建时，在包目录运行：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r engine/requirements.txt pytest ruff
```

然后从本仓库根目录执行：

```powershell
npm run check
npm test
.venv/Scripts/python.exe -m ruff check engine/xborder tests
npm run pack:check
git diff --check
```

根测试脚本自动选择 `.venv`；`XBORDER_TEST_PYTHON` 可显式指定其他解释器。
Windows 本地环境仍依赖原基础 Python，不能作为可移植运行时分发。
运行缓存默认位于 `~/.cache/xborder-research`，不属于安装归档；`engineDir` 默认取包内 `engine/`。
原 monorepo 收拢时的历史审计与 Host 验证见 [收拢记录](docs/xborder-standalone-retirement-20261128.md)。
