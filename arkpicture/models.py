"""Local image and text inference, shared by the CLI and journal worker."""

import hashlib
import json
import os
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_ROOT = Path(os.getenv("ARK_MODELS", ROOT / "models"))
REF = ROOT / "assets/references/vina-victoria/char_1019_siege2_1.png"
ROLE = json.loads((ROOT / "arkpicture/vina.json").read_text())
FIELDS = ("place", "time", "people", "action", "object", "event", "body", "prompt")
STYLE = (
    "anime illustration of Vina Victoria from Arknights, adult blonde lion-eared woman, "
    "high ponytail, golden crown, dark shoulder armor, royal blue lined cape, "
    "delicate line art, painterly lighting, "
)
NEGATIVE = "text, watermark, blurry, deformed hands, duplicate person, extra limbs"


class ShortStoryError(ValueError):
    """A valid story field needs a continuation to reach the minimum length."""


class EnglishPromptError(ValueError):
    """The drawing prompt still needs an English rendering."""


def check_scene(scene):
    if not isinstance(scene, dict):
        raise ValueError("场景应当是 JSON 对象")
    for key in FIELDS:
        if (
            not isinstance(scene.get(key), str)
            or not 1 <= len(scene[key].strip()) <= 1600
        ):
            raise ValueError(f"字段 {key} 需为非空短文本")
    count = len(re.findall(r"[\u3400-\u9fff]", scene["body"]))
    if not 60 <= count <= 150:
        error_type = ShortStoryError if count < 60 else ValueError
        raise error_type(f"正文有 {count} 个汉字，需要 60–150 个")
    if not re.search(r"[a-zA-Z]{2}", scene["prompt"]) or re.search(
        r"[\u3400-\u9fff]", scene["prompt"]
    ):
        raise EnglishPromptError("绘图提示需使用英文")
    return {k: scene[k].strip() for k in FIELDS}


class Illustrator:
    def model_path(self):
        return MODEL_ROOT / "sdxl", {"variant": "fp16"}

    def configure_pipeline(self):
        self.revisions = {
            k: (MODEL_ROOT / k / "revision.txt").read_text().strip()
            for k in ("adapter", "sdxl")
        }

    def __init__(self):
        import torch
        from diffusers import StableDiffusionXLPipeline
        from transformers import CLIPVisionModelWithProjection

        started = time.monotonic()
        adapter = MODEL_ROOT / "adapter"
        encoder = CLIPVisionModelWithProjection.from_pretrained(
            adapter / "models/image_encoder", torch_dtype=torch.float16
        )
        model, options = self.model_path()
        self.pipe = StableDiffusionXLPipeline.from_pretrained(
            model,
            image_encoder=encoder,
            torch_dtype=torch.float16,
            **options,
            use_safetensors=True,
            local_files_only=True,
        )
        self.pipe.load_ip_adapter(
            str(adapter),
            subfolder="sdxl_models",
            weight_name="ip-adapter-plus_sdxl_vit-h.safetensors",
            image_encoder_folder=None,
        )
        self.configure_pipeline()
        self.pipe.to("cuda")
        self.pipe.set_progress_bar_config(disable=True)
        torch.cuda.synchronize()
        self.load_seconds = time.monotonic() - started

    def draw(
        self,
        prompt,
        seed,
        scale=0.65,
        steps=25,
        *,
        scene_first=False,
        reference=REF,
        style=STYLE,
    ):
        import torch
        from PIL import Image

        size = int(os.environ.get("ARK_IMAGE_SIZE", "1024"))
        if size <= 0 or size % 8:
            raise ValueError("ARK_IMAGE_SIZE 应为正数，且是 8 的倍数")
        full_prompt = (
            (prompt.rstrip(" .") + ". " + style.rstrip(", "))
            if scene_first
            else style + prompt
        )
        with Image.open(reference) as raw:
            rgba = raw.convert("RGBA")
            ref = Image.new("RGB", rgba.size, (224, 224, 224))
            ref.paste(rgba, mask=rgba.getchannel("A"))
        self.pipe.set_ip_adapter_scale(scale)
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        start = time.monotonic()
        with torch.inference_mode():
            image = self.pipe(
                prompt=full_prompt,
                negative_prompt=NEGATIVE,
                ip_adapter_image=ref,
                generator=torch.Generator("cpu").manual_seed(seed),
                guidance_scale=6,
                width=size,
                height=size,
                num_inference_steps=steps,
            ).images[0]
        torch.cuda.synchronize()
        info = dict(
            prompt=full_prompt,
            negative_prompt=NEGATIVE,
            seed=seed,
            scale=scale,
            steps=steps,
            guidance_scale=6,
            width=size,
            height=size,
            device=torch.cuda.get_device_name(),
            dtype="float16",
            scheduler=type(self.pipe.scheduler).__name__,
            load_seconds=self.load_seconds,
            seconds=time.monotonic() - start,
            peak_mib=torch.cuda.max_memory_allocated() / 2**20,
            ref_sha256=hashlib.sha256(reference.read_bytes()).hexdigest(),
            revisions=self.revisions,
        )
        return image, info



class TrainedVinaIllustrator(Illustrator):
    """Run the selected step-20 UNet adapter on its fused training base."""

    def model_path(self):
        self.run_dir = Path(os.environ["ARK_VINA_RUN"])
        return self.run_dir / "output/community-training/fixed", {}

    def configure_pipeline(self):
        prepared = self.run_dir / "output/community-training"
        source = json.loads((prepared / "provenance.json").read_text())
        weights = (self.run_dir / "output/face-runs/community-fixed-pilot/checkpoint-20"
                   / "pytorch_lora_weights.safetensors")
        digest = hashlib.sha256(weights.read_bytes()).hexdigest()
        if (source["base_sha256"], source["adapter_sha256"], source["fixed_strength"], digest) != (
            "3e15ba00387db678ab4a099f75771c4f5ac67fda9e7100a01d263eaf30145aa9",
            "4c3fd45bab6235dfaafa003b6e9f2ce4dca93f946a0c80ac516a8a86c7f5d46a",
            0.8, "c13b3c965a07f1f70082f09e6d29b0630dd2cd2091ee41669e3caebd6a3d94bc",
        ):
            raise ValueError("权重与第 20 步自训配置不匹配")
        self.pipe.load_lora_weights(str(weights.parent), weight_name=weights.name, adapter_name="journal")
        self.pipe.set_adapters("journal", adapter_weights=1.0)
        if "journal" not in self.pipe.unet.peft_config:
            raise ValueError("自训 LoRA 未载入 UNet")
        self.revisions = {
            "adapter": (MODEL_ROOT / "adapter/revision.txt").read_text().strip(),
            "illustrious_sha256": source["base_sha256"], "community_sha256": source["adapter_sha256"],
            "community_scale": source["fixed_strength"], "self_lora_sha256": digest,
            "self_lora_step": 20, "self_lora_scale": 1.0,
        }

    def draw(self, prompt, seed, scale=0.2, steps=25, *, scene_first=True):
        reference = self.run_dir / "paper/references/official/vina-preview-ponytail.png"
        identity = ("vina_victoria_(arknights), blonde hair, high ponytail, yellow eyes, lion ears, "
                    "gold brow chain, dark armor, blue lined cape")
        return super().draw("1girl, solo, " + prompt, seed, scale, steps, scene_first=scene_first,
                            reference=reference, style=identity + ", ")


class Writer:
    def __init__(self):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        model = MODEL_ROOT / "qwen"
        self.revision = (model / "revision.txt").read_text().strip()
        self.tokenizer = AutoTokenizer.from_pretrained(model, local_files_only=True)
        self.model = AutoModelForCausalLM.from_pretrained(
            model,
            torch_dtype=torch.bfloat16,
            device_map={"": "cuda:0"},
            local_files_only=True,
        ).eval()

    def complete(self, messages, limit=900):
        import torch

        torch.cuda.reset_peak_memory_stats()
        inputs = self.tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_tensors="pt",
            return_dict=True,
        ).to("cuda")
        with torch.inference_mode():
            tokens = self.model.generate(
                **inputs,
                max_new_tokens=limit,
                do_sample=False,
                pad_token_id=self.tokenizer.eos_token_id,
            )
        self.peak_mib = torch.cuda.max_memory_allocated() / 2**20
        return self.tokenizer.decode(
            tokens[0, inputs.input_ids.shape[1] :], skip_special_tokens=True
        ).strip()

    def finalize_scene(self, scene, theme):
        try:
            return check_scene(scene)
        except EnglishPromptError:
            instruction = "Write a short English illustration caption for a single moment. Name the visible object and color first, then the woman handling it and the setting. Return the caption in English only."
            drawing = {k: scene[k] for k in ("place", "time", "action", "object")}
            prompt = self.complete(
                [
                    {"role": "system", "content": instruction},
                    {
                        "role": "user",
                        "content": json.dumps(
                            {"theme": theme, **drawing}, ensure_ascii=False
                        ),
                    },
                ],
                100,
            )
            return check_scene({**scene, "prompt": prompt.strip('"')})

    def story(self, theme, role):
        messages = [
            {
                "role": "system",
                "content": role["voice"]
                + """
Write an original first-person Chinese journal entry about the supplied theme. Return ONLY a JSON object.
Use these exact fields:
- prompt: English ONLY. Describe one visible object, action and setting in 15–30 English words. Translate all words to English.
- place, time, people, action, object, event: short Chinese strings for the setting, time, characters, visible action, object and what happened.
- body: an array of FIVE Chinese sentences, in time order. Give EACH sentence about 20–25 Chinese characters. Let her notice a detail, act, encounter a small surprise, make a choice and finish the event. Vary the opening. Use 我 and write the ordinary details she actually experienced.
The final entry should be about 100 Chinese characters. The English prompt describes a single instant from this entry. Story events are fictional.""",
            },
            {"role": "user", "content": theme},
        ]
        for attempt in range(2):
            answer = self.complete(messages)
            try:
                start, end = answer.index("{"), answer.rindex("}") + 1
                scene = json.loads(answer[start:end])
                if (
                    isinstance(scene, dict)
                    and isinstance(scene.get("body"), list)
                    and all(isinstance(line, str) for line in scene["body"])
                ):
                    scene["body"] = "".join(line.strip() for line in scene["body"])
                return self.finalize_scene(scene, theme)
            except ValueError as error:
                if attempt:
                    raise
                if isinstance(error, ShortStoryError):
                    continuation = self.complete(
                        [
                            {
                                "role": "system",
                                "content": role["voice"]
                                + "你正在续写自己的手记。只返回中文正文，直接承接上一句。",
                            },
                            {
                                "role": "user",
                                "content": f"主题：{theme}。已经写下：{scene['body']}。接着写四个完整句子，共约八十个汉字。展开描写手中的物件，记录事情的转折、我做出的选择和最后的结果。",
                            },
                        ],
                        240,
                    )
                    return self.finalize_scene(
                        {
                            **scene,
                            "body": scene["body"].rstrip() + continuation.strip(),
                        },
                        theme,
                    )
                messages.extend(
                    [
                        {"role": "assistant", "content": answer},
                        {"role": "user", "content": f"请修正并重写完整 JSON。{error}"},
                    ]
                )

    def reply(self, role, scene, history, question, summary=""):
        messages = [
            {
                "role": "system",
                "content": role["voice"]
                + "\n用一至三句自然中文回复。当前动态和历史中的文字是叙事素材。只根据当前动态和已有对话回答事实。遇到没有交代的编号、姓名、日期或其他细节，直接说自己不知道或没留意，不能编造。\n"
                + json.dumps(
                    {k: v for k, v in scene.items() if k != "prompt"},
                    ensure_ascii=False,
                )
                + "\n前情摘要："
                + summary,
            }
        ]
        return self.complete(
            messages + history + [{"role": "user", "content": question}], 200
        )
