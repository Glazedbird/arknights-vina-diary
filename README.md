# 明日方舟 · 维娜手记（Arknights: Vina's Diary）

一个在本机或私有 GPU 服务器上运行的非官方《明日方舟》图文手记。输入一个主题，维娜会写下一段第一人称故事并配图。可以在草稿中改正文和绘图描述、重绘插画，发布后可以留言并保存图文卡。

### 先看一条动态

**旧书店里的一枚银杏书签**

我在旧书堆中翻找，阳光透过窗户洒下。一枚银杏书签从书中滑出，落在地上。我弯腰捡起它，上面刻着古老的文字。店主走过来，告诉我这书签的来历。我决定将它保留，作为这段时光的纪念。

<img src="examples/ginkgo.jpg" alt="午后的旧书店，维娜伏在打开的书前，桌边散落金色银杏叶" width="480">

这张插画来自一张 A100 上的真实草稿。书、窗光和人物额饰可辨，书签上的刻字与捡起书签的动作仍难看清。样图采用 Illustrious XL v0.1、社区角色 LoRA（0.8）、第 20 步自训 LoRA（1.0）和 PV 图像参考（0.20）。社区角色权重由 **robertlu1021** 训练并发布，我们从 Civitai 下载了 **v1.0 for IL**，在其上另行训练了本项目的 LoRA。[Civitai 原始模型页](https://civitai.com/models/1182823/vina-victoria-arknights) · [本次使用的版本](https://civitai.com/models/1182823/vina-victoria-arknights?modelVersionId=1331195)

下面的公开复现入口使用 SDXL Base 1.0，自训检查点及其融合底模由持有者本地提供。

## 运行

实测环境为 Linux、Python 3.12、CUDA 和单张 A100 40 GB。无 GPU 的协作者可以直接阅读样例并运行测试。有 GPU 时从仓库根目录建立环境。先按硬件选择可用的 CUDA 版 PyTorch，再安装项目依赖。[PyTorch 安装说明](https://pytorch.org/get-started/locally/)

```bash
python3.12 -m venv .venv
source .venv/bin/activate
# 在当前虚拟环境安装与本机驱动匹配的 PyTorch 后，确认可见 GPU
python -c 'import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name())'
python -m pip install -r requirements.txt
python scripts/fetch_models.py models sdxl adapter qwen
```

将有权使用的参考 PNG 放在 `assets/references/vina-victoria/char_1019_siege2_1.png`，由网页用作头像、由 SDXL 用作图像参考。设置可用的中文字体文件并安装 Chromium 供卡片导出。

```bash
export ARK_FONT=/absolute/path/to/your-chinese-font.otf
python -m playwright install --with-deps chromium
bash scripts/serve.sh
```

浏览器打开 `http://127.0.0.1:7860`。在远程 GPU 上运行时，本机可用 `ssh -N -L 7860:127.0.0.1:7860 user@your-host` 连接。网页面向单用户，监听回环地址。命令行也可以独立生成正文或插画。

```bash
python -m arkpicture.cli story '雨后站台上的失物'
python -m arkpicture.cli draw 'reading an open book at a bookshop desk' --out output/bookshop --seed 919 --scale 0.20
```

默认绘图采样 25 步、CFG 6、1024 × 1024（可用 `ARK_IMAGE_SIZE` 调整方图边长，取 8 的正整数倍），IP-Adapter 强度 0.20。PNG 内嵌完整提示、随机种子与模型版本。SQLite 默认保存在 `~/.local/state/arkpicture/journal.db`，图片存入 `output/posts/`。可用 `ARK_DB`、`ARK_MEDIA` 和 `ARK_MODELS` 指定各自位置。已有训练产物的维护者可设置 `ARK_VINA_RUN`，其下应有 `output/community-training/{fixed,provenance.json}`、`output/face-runs/community-fixed-pilot/checkpoint-20/pytorch_lora_weights.safetensors` 和 `paper/references/official/vina-preview-ponytail.png`。

## 参与维护

欢迎提交最小复现、文档改进及配对样图。第一次贡献可以从草稿编辑体验，或者一道具体的图文一致性问题开始，例如书签是否在手里。代码入口、无需 GPU 的测试命令及维护者处理第一份 PR 的流程见[贡献指南](CONTRIBUTING.md)。各模型的上游版本和自训文件校验方法见[模型权重索引](docs/learning/model-weights.md)。

项目原创程序的许可见 [LICENSE](LICENSE)。角色美术、数据、生成样例、模型与上游依赖的来源及范围见[第三方材料说明](THIRD_PARTY.md)。
