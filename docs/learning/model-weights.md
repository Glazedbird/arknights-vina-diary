# 模型权重去哪里找

重装维娜手记时，可以从 GitHub 查模型的发布者、固定版本和下载方式。公开版的基础推理依赖可从上游下载；要复现 README 中银杏书签样图的配置，还需要维护者保存的自训文件。[项目样例与运行说明](../../README.md) · [第三方材料与署名](../../THIRD_PARTY.md)

| 要找的模型 | 去哪里找 | 在项目中的用途 |
|---|---|---|
| Qwen2.5-7B-Instruct | [Hugging Face 固定版本](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/tree/a09a35458c702b33eeacc393d103063234e8bc28) | 生成故事和留言 |
| IP-Adapter Plus SDXL 与图像编码器 | [Hugging Face 固定版本](https://huggingface.co/h94/IP-Adapter/tree/018e402774aeeddd60609b4ecdb7e298259dc729) | 把参考图用于配图生成。只需下载脚本列出的文件 |
| SDXL Base 1.0 | [Hugging Face 固定版本](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/tree/462165984030d82259a11f4367a4eed129e94a7b) | 公开版默认绘图底模、早期实验基线 |
| Illustrious XL v0.1 | [Hugging Face 指定文件](https://huggingface.co/OnomaAIResearch/Illustrious-xl-early-release-v0/blob/dca0dac303e6dc4b0c31d8001bc685b89b5d0204/Illustrious-XL-v0.1.safetensors) | 银杏样图的原始绘图底模 |
| 社区维娜 LoRA | [Civitai 作者发布页，版本 1331195](https://civitai.com/models/1182823/vina-victoria-arknights?modelVersionId=1331195) | robertlu1021 的 v1.0 for IL，项目使用强度 0.8 |
| 项目自训 LoRA | 维护者本地或私有备份，见下文 | 银杏样图用第 20 步权重，强度 1.0。目前没有公开下载链接 |

在已安装依赖的仓库根目录运行下面的命令，可取得表格前三项。脚本固定了上游版本并校验下载内容。Illustrious 与社区 LoRA 的入口单独列在上表。[下载脚本](../../scripts/fetch_models.py)

```bash
python scripts/fetch_models.py models sdxl adapter qwen
```

## 怎样认出要恢复的自训文件

从运行目录起，样图所用的文件是 `output/face-runs/community-fixed-pilot/checkpoint-20/pytorch_lora_weights.safetensors`。它有 46,615,272 字节。实验中的其他 LoRA 也可能同名同大小，在 WSL 中可以计算 SHA-256，与公开推理代码记录的版本核对。[推理代码](../../arkpicture/models.py)

```bash
sha256sum output/face-runs/community-fixed-pilot/checkpoint-20/pytorch_lora_weights.safetensors
```

预期摘要为 `c13b3c965a07f1f70082f09e6d29b0630dd2cd2091ee41669e3caebd6a3d94bc`。维护者恢复整套样图配置时，还要准备带来源记录的已合并底模和相应的参考图，路径见项目 README。以后若为自训文件建立 Hugging Face 模型仓库，可在本表补入仓库与固定版本。个人网盘中的备份位置和提取码可记在私人备份清单里。

把本页链接交给 ChatGPT，说「假设我刚换电脑，请带我从这个表恢复模型」。可以先回答一道题：下载脚本跑完后，若要加载银杏样图所用的第 20 步 LoRA，还缺哪些文件，怎样验证拿到的是正确版本？[学习索引](README.md)
