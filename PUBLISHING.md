# 打包、导出与发布

## 1. 本地 npm tarball

```bash
cd dsh-xborder
npm pack --dry-run
npm run pack
```

产物：`dist/dsh-xborder-1.1.0.tgz`。

这个 tarball 内含：

- `index.js`（Host）
- `client.js`（Client + 5–6 张 SVG 图）
- `engine/`（Python 研究引擎，含自动 A/H 识别）
- locale、icon、README、PUBLISHING

安装：

```bash
plugin_manager install_bundle /absolute/path/to/dsh-xborder-1.1.0.tgz
```

首次运行前安装 Python 依赖：

```bash
python -m pip install -r engine/requirements.txt
```

## 2. 源码目录

源码仓库：<https://github.com/Saltflow/dsh-xborder>。
克隆后可以把仓库目录的绝对路径交给 `plugin_manager install_bundle`。
只分发源码和 `npm run pack` 生成的 tarball；旧 zip 产物不作为发布依据。

## 3. 发布到 npm

包名为 `dsh-xborder`，公开发布到 npm 官方 registry。
先完成下方检查，再登录并发布已检查的 tarball：

```bash
npm login --registry https://registry.npmjs.org/
npm run pack
npm publish ./dist/dsh-xborder-1.1.0.tgz --dry-run --access public
npm publish ./dist/dsh-xborder-1.1.0.tgz --access public --registry https://registry.npmjs.org/
npm view dsh-xborder@1.1.0 version dist.integrity --registry https://registry.npmjs.org/
```

凭据不应写进仓库。发布后比较 registry 返回的 integrity 与本地 tarball；
仅打包成功或 dry-run 成功不代表已经发布。npm 版本一经发布不能覆盖，后续发布需升级版本。

## 4. 发布前检查

```bash
node --check index.js
node --check client.js
npm pack --dry-run
python -m pip install -r engine/requirements.txt
python -m pytest -q          # 在 dsh-xborder/ 中运行随仓库提供的测试
```

- 不要在包里包含 `data/cache/`、`.cache/`、`dist/`、`node_modules/`。
- 运行时缓存默认写到 `~/.cache/xborder-research`，不会污染包目录。
- `engineDir` 默认指向包内 `engine/`，不再依赖当前工作区绝对路径。
