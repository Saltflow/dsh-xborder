# XBorder 源码分发与本地安装

本仓库根目录是独立 XBorder bundle。包名 `dsh-xborder`，保持 `private: true`，不发布 npm。

同仓的 [日 K 看板](kline-board/README.md) 使用独立包 `@local/kline-board`。下文安装命令仅安装 XBorder。看板需单独添加 `kline-board/` 的绝对路径，或在该目录执行 `npm pack`。根目录的 `npm run pack:check` 同时预览两份归档。
源码位置为 [Saltflow/dsh-xborder](https://github.com/Saltflow/dsh-xborder)。发布前单独复核第三方数据与样本的分发范围。

## 1. 定位包

进入本仓库根目录，在 PowerShell 运行 `(Get-Location).Path` 或 POSIX shell 运行 `pwd -P` 获取绝对路径；替换下文 `<abs-path-to-xborder>`。
需要固定版本时，在本仓库检出目标提交后打包。

## 2. 本地 npm tarball

从包目录运行：

```powershell
npm pack --dry-run
npm run pack
```

当前产物为 `dist/dsh-xborder-1.8.0.tgz`，版本随 package.json。
归档包含 Host/Client、Python 引擎、locale、icon 和包文档；分发清单由 `files` 字段限定。

```text
plugin_manager install_bundle "<abs-path-to-xborder>"
# 或安装已检查的归档
plugin_manager install_bundle "<abs-path-to-xborder>/dist/dsh-xborder-1.8.0.tgz"
```

不要在 DSH profile 手工运行包管理器覆盖其他依赖。开发模式可链接本仓库，Python 指向本仓库的虚拟环境。变更后核对 Host 返回的引擎目录和 Python 路径。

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
Codex 开发目录可以在仓库根运行 `.venv/Scripts/python.exe scripts/build_codex_plugin.py --out dist/codex-dev --dev` 生成，输出目录需不存在。安装该本地市场后核对 `dev-source.txt` 指向本仓库。参见[迁移记录](docs/standalone-20261215.md)。
