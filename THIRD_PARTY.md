# 素材与模型来源

MIT 许可适用于本项目原创程序。角色名称、官方立绘、剧情图、生成插画、第三方软件及模型各有其权利来源。此仓库提供模型获取脚本与版本标识；使用者需自行查阅相应模型卡及参考素材条件。新增参考原画、权重和训练数据通过来源链接交换。

| 用途 | 来源 |
|---|---|
| 首版生成底模 | [Stability AI · SDXL Base 1.0](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0) |
| 参考图条件 | [h94 · IP-Adapter](https://huggingface.co/h94/IP-Adapter) |
| 故事和对话 | [Qwen2.5-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct) |
| 银杏样图的底模 | [OnomaAIResearch · Illustrious XL v0.1](https://huggingface.co/OnomaAIResearch/Illustrious-xl-early-release-v0) |
| 银杏样图的社区角色权重 | robertlu1021 · Vina Victoria (Arknights) · [Civitai 原始模型页](https://civitai.com/models/1182823/vina-victoria-arknights) · [v1.0 for IL，版本 1331195](https://civitai.com/models/1182823/vina-victoria-arknights?modelVersionId=1331195) |
| 维娜角色与官方美术 | [明日方舟官方网站](https://ak.hypergryph.com/) |

本次从 Civitai 下载的社区权重文件为 `vina_victoria_arknights_for_IL-000011.safetensors`，SHA-256 为 `4c3fd45bab6235dfaafa003b6e9f2ce4dca93f946a0c80ac516a8a86c7f5d46a`。

`examples/ginkgo.jpg` 为本项目生成的插画预览。模型下载脚本锁定基础推理模型 revision，并在本地校验下载文件。请将自己的输入与权重放在被 Git 忽略的目录中。
