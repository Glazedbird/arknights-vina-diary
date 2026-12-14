import argparse
import json
import tempfile
from pathlib import Path
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from .models import Illustrator, ROLE, Writer

SCENES = {
    "portrait": "front-facing half-length portrait in a quiet Victorian railway waiting room, wooden benches",
    "profile": "full body in side profile, walking under a glass station roof after rain, wide shot",
    "action": "reaching for a canvas bag on a wooden bench in a sunny market square, dynamic three-quarter view",
}


def save_image(engine, folder, name, prompt, seed, scale, steps, *, scene_first=False):
    folder.mkdir(parents=True, exist_ok=True)
    png = folder / (name + ".png")
    meta = folder / (name + ".json")
    image, info = engine.draw(prompt, seed, scale, steps, scene_first=scene_first)
    # Keep the parameters with the pixels even if the sidecar write is interrupted.
    serialized = json.dumps(info, ensure_ascii=False, indent=2)
    tags = PngInfo()
    tags.add_itxt("arkpicture", serialized)
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        pending = Path(staging)
        image.save(pending / png.name, format="PNG", pnginfo=tags)
        with Image.open(pending / png.name) as check:
            check.verify()
        (pending / meta.name).write_text(serialized)
        (pending / meta.name).replace(meta)
        (pending / png.name).replace(png)
    print(name, round(info["seconds"], 2), "s", flush=True)


def main():
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="command", required=True)
    for kind in ("draw", "baseline"):
        sub = actions.add_parser(kind)
        sub.add_argument("--out", type=Path, required=True)
        sub.add_argument("--steps", type=int, default=25)
        if kind == "draw":
            sub.add_argument("prompt")
            sub.add_argument("--seed", type=int, default=42)
            sub.add_argument("--scale", type=float, default=0.65)
    story = actions.add_parser("story")
    story.add_argument("theme")
    args = parser.parse_args()
    if args.command == "story":
        print(
            json.dumps(Writer().story(args.theme, ROLE), ensure_ascii=False, indent=2)
        )
        return
    engine = Illustrator()
    if args.command == "draw":
        save_image(
            engine, args.out, "image", args.prompt, args.seed, args.scale, args.steps
        )
        return
    for scene, prompt in SCENES.items():
        for seed in (42, 73, 101, 202):
            for name, scale in (("ref", 0.65), ("text", 0.0)):
                save_image(
                    engine,
                    args.out,
                    f"{scene}-{seed}-{name}",
                    prompt,
                    seed,
                    scale,
                    args.steps,
                )


if __name__ == "__main__":
    main()
