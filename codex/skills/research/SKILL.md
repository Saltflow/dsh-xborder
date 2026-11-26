---
name: research
description: 用 XBorder 研究指定上市证券、比较同行与三情景估值、回放估值快照，或打开可拖动参数的本地估值工作台。
---

从本文件向上三级取插件根目录。在执行命令时使用插件文件的绝对路径，保留用户当前工作目录以便输出报告。使用已安装 engine/requirements.txt 依赖的 Python。以下 <plugin> 代表插件根目录。

- 研究证券时，保留用户指定的上市地。在工作区选择一个新的输出文件名，运行 `python "<plugin>/run.py" report 00883.HK --out "<output>.md" --json "<output>.json"`。用用户的证券替换示例代码。使用已有缓存，只有明确要求更新才传 --refresh；仅缓存研究传 --offline。
- 阅读生成的 Markdown 和 JSON，报告证券、资料日期、报价币种、模型、三场景价格与相应 hurdle。按引擎原样说明输入缺口、代理假设或不可估值的原因。
- 调整已有研究时从 JSON 的 workbench.recipe 或导出的 recipe 开始，保留 snapshot 和 model_version，按模型参数单位修改副本。通过 `python "<plugin>/run.py" recalculate --input "<recipe>.json" --out "<new>.md" --json "<new>.json"` 离线重算。原始报告与实验分别保存。如需以美元/桶等经营单位编辑，使用交互工作台。
- 用户要打开工作台、调滑块或看图时，在一个可持续到用户结束操作的终端会话中运行 `node "<plugin>/workbench.mjs"`。将启动时实际打印的本机地址作为可点击链接交给用户，有内置浏览器时可打开。工作台使用同一套研究、重算、图表、导入导出与打印功能。在用户要求关闭时停止该会话。只在请求时启动。
- Python 可执行文件可用 XBORDER_PYTHON 指定给工作台。缺依赖时说明缺少的模块及 engine/requirements.txt 的安装位置。
