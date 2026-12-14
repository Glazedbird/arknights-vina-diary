"""Fetch the pinned inference files to a staging directory or the server model root."""

import argparse
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

MODELS = {
    "sdxl": (
        "stabilityai/stable-diffusion-xl-base-1.0",
        "462165984030d82259a11f4367a4eed129e94a7b",
    ),
    "adapter": ("h94/IP-Adapter", "018e402774aeeddd60609b4ecdb7e298259dc729"),
    "qwen": ("Qwen/Qwen2.5-7B-Instruct", "a09a35458c702b33eeacc393d103063234e8bc28"),
}


def wanted(model, name):
    if model == "qwen":
        return name.endswith((".json", ".safetensors", ".txt")) or name == "LICENSE"
    if model == "adapter":
        return name in {
            "models/image_encoder/config.json",
            "models/image_encoder/model.safetensors",
            "sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors",
        }
    return (
        name in {"LICENSE.md", "model_index.json", "scheduler/scheduler_config.json"}
        or name.startswith(("tokenizer/", "tokenizer_2/"))
        or (
            name.split("/")[0] in {"unet", "vae", "text_encoder", "text_encoder_2"}
            and name.endswith(("config.json", ".fp16.safetensors"))
        )
    )


def matches(path, item):
    if not path.is_file() or path.stat().st_size != item["size"]:
        return False
    if item.get("lfs"):
        with path.open("rb") as file:
            return (
                hashlib.file_digest(file, "sha256").hexdigest() == item["lfs"]["sha256"]
            )
    data = path.read_bytes()
    return (
        hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        == item["blobId"]
    )


def fetch(root, model):
    repo, revision = MODELS[model]
    endpoint = os.getenv("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    api = requests.get(
        f"{endpoint}/api/models/{repo}/revision/{revision}",
        params={"blobs": "true"},
        timeout=30,
    )
    api.raise_for_status()

    def download(item):
        name, size = item["rfilename"], item["size"]
        path = root / model / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if matches(path, item):
            return
        temp = path.with_suffix(path.suffix + ".part")
        url = f"{endpoint}/{repo}/resolve/{revision}/{name}"
        for attempt in range(4):
            try:
                offset = temp.stat().st_size if temp.exists() else 0
                if offset != size:
                    headers = {"Range": f"bytes={offset}-"} if offset else {}
                    with requests.get(
                        url,
                        headers=headers,
                        stream=True,
                        timeout=(15, 90),
                        params={"download": "true", "attempt": attempt},
                    ) as response:
                        response.raise_for_status()
                        with temp.open(
                            "ab" if response.status_code == 206 and offset else "wb"
                        ) as out:
                            for block in response.iter_content(1024 * 1024):
                                out.write(block)
                if temp.stat().st_size != size:
                    raise OSError(f"incomplete {name}")
                if not matches(temp, item):
                    temp.unlink()
                    raise OSError(f"checksum mismatch {name}")
                temp.replace(path)
                print(model, name, size, flush=True)
                return
            except (OSError, requests.RequestException):
                if attempt == 3:
                    raise

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(
            pool.map(
                download,
                [i for i in api.json()["siblings"] if wanted(model, i["rfilename"])],
            )
        )
    (root / model / "revision.txt").write_text(revision + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("models", nargs="+", choices=MODELS)
    args = parser.parse_args()
    for key in args.models:
        fetch(args.root, key)
