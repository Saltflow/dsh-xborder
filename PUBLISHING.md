# 私有 Git 分发与本地安装

无需 npm 账号或 npm registry。`package.json` 保留 `private: true`，防止误发布。
此字段不会设置 GitHub 可见性；远端仓库必须单独创建为 Private。

## 1. 本地 npm tarball

```bash
cd dsh-xborder
npm pack --dry-run
npm run pack
```

产物：`dist/dsh-xborder-1.3.0.tgz`。

这个 tarball 内含：

- `index.js`、`research.js`（Host、报告证据研究）
- `client.js`（Client + 5–6 张 SVG 图）
- `engine/`（Python 研究引擎，含自动 A/H 识别）
- locale、icon、README、PUBLISHING

安装：

```bash
plugin_manager install_bundle /absolute/path/to/dsh-xborder-1.3.0.tgz
```

首次运行前安装 Python 依赖：

```bash
python -m pip install -r engine/requirements.txt
```

## 2. 源码目录

目标私有源码仓库：<https://github.com/Saltflow/dsh-xborder>。
仓库所有者在 GitHub 创建名为 `dsh-xborder` 的空仓库，选择 Private，
不初始化 README、许可证或 `.gitignore`。本地仓库已准备好上述文件和提交。

上传（先确认远端确实为 Private）：

```bash
git push -u origin main
```

使用已授权给 GitHub 账号的 SSH 密钥克隆：

```bash
git clone git@github.com:Saltflow/dsh-xborder.git
```

克隆后可以把仓库目录的绝对路径交给 `plugin_manager install_bundle`。
只分发源码和 `npm run pack` 生成的 tarball；旧 zip 产物不作为发布依据。

## 3. 使用 npm 工具从 Git 安装

npm 也可以直接读取 Git 仓库，不经过 npm registry，因而无需 npm 注册或登录。
安装端必须安装 Git，并具备该私有仓库的 SSH 访问权限：

```bash
npm install "git+ssh://git@github.com/Saltflow/dsh-xborder.git#main"
```

需要固定版本时，将 `main` 替换为目标提交 SHA。
上述命令只安装 npm 包；在 DSH 中启用插件仍需通过其插件管理器安装目录或 tarball，
并安装 Python 依赖。访问凭据不应写进仓库。

## 4. 分发前检查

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
