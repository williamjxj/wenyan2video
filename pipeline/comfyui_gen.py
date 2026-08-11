#!/usr/bin/env python3
"""Phase 3: script.json scenes -> 插图 (ComfyUI API)

画风（checkpoint/步数/CFG/采样器）、比例、种子由 variant.json 决定：
  prompt = scene.prompt(内容) + ART_STYLES[style].tail(画风后缀)
画风/比例/内容变化时自动清空旧图重出（scenes/.meta.json 记录签名）。
输出: work/<story_id>/scenes/scene_000.png ...
"""
import json
import os
import shutil
import sys
import time
import urllib.request

import requests

from variants import ART_STYLES, NEGATIVE_BASE, RATIOS, load_variant

COMFY_URL = "http://127.0.0.1:8188"
TIMEOUT_S = 3600  # CPU 模式单张可能较久


def build_workflow(prompt: str, seed: int, prefix: str, style: dict, w: int, h: int) -> dict:
    return {
        "3": {
            "class_type": "KSampler",
            "inputs": {
                "cfg": style["cfg"], "denoise": 1.0,
                "latent_image": ["5", 0], "model": ["4", 0],
                "negative": ["7", 0], "positive": ["6", 0],
                "sampler_name": style["sampler"], "scheduler": style["scheduler"],
                "seed": seed, "steps": style["steps"],
            },
        },
        "4": {"class_type": "CheckpointLoaderSimple",
              "inputs": {"ckpt_name": style["checkpoint"]}},
        "5": {"class_type": "EmptyLatentImage",
              "inputs": {"batch_size": 1, "height": h, "width": w}},
        "6": {"class_type": "CLIPTextEncode",
              "inputs": {"clip": ["4", 1], "text": prompt}},
        "7": {"class_type": "CLIPTextEncode",
              "inputs": {"clip": ["4", 1], "text": NEGATIVE_BASE}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage",
              "inputs": {"filename_prefix": prefix, "images": ["8", 0]}},
    }


def scenes_signature(variant: dict, prompts: list) -> dict:
    return {"style": variant["art_style"], "ratio": variant["ratio"],
            "seed": variant["seed"], "prompts": prompts}


def scenes_need_redraw(scenes_dir: str, variant: dict, prompts: list) -> bool:
    meta_p = os.path.join(scenes_dir, ".meta.json")
    if not os.path.exists(meta_p):
        return True
    try:
        meta = json.load(open(meta_p, encoding="utf-8"))
    except Exception:
        return True
    return meta.get("sig") != scenes_signature(variant, prompts)


def submit(prompt_text: str, seed: int, prefix: str, style: dict, w: int, h: int) -> str:
    payload = {"prompt": build_workflow(prompt_text, seed, prefix, style, w, h)}
    resp = requests.post(f"{COMFY_URL}/prompt", json=payload, timeout=30)
    resp.raise_for_status()
    return resp.json()["prompt_id"]


def wait_done(prompt_id: str) -> list:
    """轮询 /history 直到完成，返回输出图片信息列表。"""
    deadline = time.time() + TIMEOUT_S
    while time.time() < deadline:
        hist = requests.get(f"{COMFY_URL}/history/{prompt_id}", timeout=15).json()
        if prompt_id in hist:
            entry = hist[prompt_id]
            if entry.get("status", {}).get("completed"):
                outputs = []
                for node in entry.get("outputs", {}).values():
                    for img in node.get("images", []):
                        outputs.append(img)
                if outputs:
                    return outputs
                raise RuntimeError("任务完成但无图片输出")
            if entry.get("status", {}).get("status_str") == "error":
                msgs = entry.get("status", {}).get("messages", [])
                raise RuntimeError(f"ComfyUI 执行错误: {msgs}")
        time.sleep(3)
    raise TimeoutError(f"ComfyUI 超时 ({TIMEOUT_S}s)")


def download_image(img_info: dict, dest: str) -> None:
    url = (f"{COMFY_URL}/view?filename={img_info['filename']}"
           f"&subfolder={img_info.get('subfolder', '')}&type={img_info.get('type', 'output')}")
    with urllib.request.urlopen(url, timeout=60) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)


def main() -> None:
    story_id = sys.argv[1] if len(sys.argv) > 1 else "s001"
    # 可选参数: 只生成第 N 张（测试用），如 "s001 0"
    only_index = int(sys.argv[2]) if len(sys.argv) > 2 else -1

    workdir = f"work/{story_id}"
    scenes_dir = f"{workdir}/scenes"
    os.makedirs(scenes_dir, exist_ok=True)

    variant = load_variant(story_id)
    style = ART_STYLES.get(variant["art_style"])
    if style is None:
        print(f"[comfy] 未知画风 {variant['art_style']}", file=sys.stderr)
        sys.exit(1)
    ratio = RATIOS[variant["ratio"]]
    w, h = ratio["gen_w"], ratio["gen_h"]
    base_seed = variant["seed"]

    script = json.load(open(f"{workdir}/script.json", encoding="utf-8"))
    scenes = script["scenes"]
    prompts = [sc["prompt"] for sc in scenes]

    if scenes_need_redraw(scenes_dir, variant, prompts):
        print(f"[comfy] 画风/比例/内容与上次不同，清空 {scenes_dir} 重出")
        for f in os.listdir(scenes_dir):
            os.remove(os.path.join(scenes_dir, f))

    # 健康检查
    try:
        requests.get(f"{COMFY_URL}/system_stats", timeout=10).raise_for_status()
    except Exception as e:
        print(f"[comfy] ComfyUI 未就绪: {e}", file=sys.stderr)
        sys.exit(1)

    indices = [only_index] if only_index >= 0 else range(len(scenes))
    for i in indices:
        scene = scenes[i]
        dest = f"{scenes_dir}/scene_{i:03d}.png"
        if os.path.exists(dest):
            print(f"[comfy] scene_{i:03d} 已存在，跳过")
            continue
        prompt = f"{scene['prompt']}, {style['tail']}"
        prefix = f"{story_id}_scene_{i:03d}"
        seed = base_seed + i
        print(f"[comfy] 生成 scene_{i:03d} ({style['name']} {w}x{h}, {style['steps']}步) ...")
        t0 = time.time()
        prompt_id = submit(prompt, seed, prefix, style, w, h)
        imgs = wait_done(prompt_id)
        download_image(imgs[0], dest)
        print(f"[comfy] scene_{i:03d} 完成，耗时 {time.time() - t0:.1f}s")

    meta = {"sig": scenes_signature(variant, prompts)}
    with open(f"{scenes_dir}/.meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(f"[comfy] 全部完成，图片位于 {scenes_dir}")


if __name__ == "__main__":
    main()
