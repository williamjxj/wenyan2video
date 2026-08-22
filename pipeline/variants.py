#!/usr/bin/env python3
"""变体引擎：每集随机组合 画风 × 音色 × 解说风格 × 比例 × BGM。

每个故事的组合记录在 work/<story_id>/variant.json：
  {"art_style": str, "voice": str, "narration": str, "ratio": str,
   "seed": int, "bgm": str|None, "bgm_volume": float, "created_at": str}

用法:
  python3 pipeline/variants.py <story_id> [--force]   # 生成/读取变体
"""
import json
import os
import random
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK_DIR = os.path.join(BASE, "work")
BGM_DIR = os.path.join(BASE, "bgm")

# ---------- 画风池：checkpoint + 采样参数 + prompt 后缀 ----------
ART_STYLES = {
    "ink_wash": {
        "name": "水墨国画",
        "checkpoint": "SDXL-TURBO/sd_xl_turbo_1.0_fp16.safetensors",
        "steps": 4, "cfg": 2.0, "sampler": "euler", "scheduler": "normal",
        "tail": "traditional Chinese ink wash painting, freehand brushwork, "
                "rice paper texture, elegant muted colors, poetic negative space",
    },
    "gongbi": {
        "name": "工笔重彩",
        "checkpoint": "SDXL-TURBO/sd_xl_turbo_1.0_fp16.safetensors",
        "steps": 4, "cfg": 2.0, "sampler": "euler", "scheduler": "normal",
        "tail": "traditional Chinese gongbi meticulous painting, fine brush lines, "
                "rich mineral colors, silk texture, decorative details",
    },
    "woodcut": {
        "name": "木刻版画",
        "checkpoint": "SDXL-TURBO/sd_xl_turbo_1.0_fp16.safetensors",
        "steps": 4, "cfg": 2.0, "sampler": "euler", "scheduler": "normal",
        "tail": "traditional Chinese woodblock print, bold black outlines, "
                "flat color blocks, folk art aesthetic, paper texture",
    },
    "cinematic": {
        "name": "电影感写实",
        "checkpoint": "juggernautXL_ragnarokBy.safetensors",
        "steps": 25, "cfg": 6.0, "sampler": "dpmpp_2m", "scheduler": "karras",
        "tail": "cinematic historical film still, epic lighting, shallow depth "
                "of field, film grain, ancient Chinese setting, period-accurate costumes",
    },
    "realistic": {
        "name": "古典写实",
        "checkpoint": "realvisxlV50_v50LightningBakedvae.safetensors",
        "steps": 6, "cfg": 2.0, "sampler": "euler", "scheduler": "normal",
        "tail": "realistic classical Chinese historical scene, natural lighting, "
                "detailed period clothing, photographic quality",
    },
    "oil_painting": {
        "name": "古典油画",
        "checkpoint": "photon_v1.safetensors",
        "steps": 25, "cfg": 5.0, "sampler": "dpmpp_2m", "scheduler": "karras",
        "tail": "classical oil painting, chiaroscuro lighting, rich brushstrokes, "
                "dramatic composition, museum masterpiece quality",
    },
    "guofeng": {
        "name": "国风古韵",
        "checkpoint": "4Guofeng4XL_v12.safetensors",
        "steps": 25, "cfg": 6.0, "sampler": "dpmpp_2m", "scheduler": "karras",
        "tail": "traditional Chinese guofeng illustration, elegant ancient Chinese "
                "aesthetic, hanfu period costumes, classical Chinese architecture, "
                "ink-wash color palette, refined brushwork, ancient China setting, "
                "no modern elements",
    },
}

NEGATIVE_BASE = ("lowres, bad anatomy, bad hands, extra fingers, text, watermark, "
                 "signature, blurry, deformed, ugly, jpeg artifacts, "
                 "modern clothing, modern hairstyle, modern makeup, western face, "
                 "caucasian, foreigner, westerner, contemporary items, smartphone, "
                 "car, jeans, t-shirt, skyscraper, modern architecture")

# ---------- 音色池 ----------
VOICES = {
    "yunjian":  {"voice": "zh-CN-YunjianNeural", "rate": "-5%",  "name": "男·纪录片"},
    "yunxi":    {"voice": "zh-CN-YunxiNeural",   "rate": "+8%",  "name": "男·青年"},
    "yunyang":  {"voice": "zh-CN-YunyangNeural", "rate": "+0%",  "name": "男·新闻"},
    "yunxia":   {"voice": "zh-CN-YunxiaNeural",  "rate": "-10%", "name": "男·浑厚"},
    "xiaoxiao": {"voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%", "name": "女·温柔"},
    "xiaoyi":   {"voice": "zh-CN-XiaoyiNeural",   "rate": "+10%", "name": "女·活泼"},
}

# ---------- 解说风格池（注入 LLM 口播稿 prompt） ----------
NARRATIONS = {
    "documentary": "历史纪录片解说风格：庄重沉稳，客观克制，用词凝练，节奏舒缓，有历史厚重感。",
    "storyteller": "传统说书人风格：有评书韵味，语气有起伏，善用设问和排比，段落结尾留悬念，引人入胜。",
    "warm": "娓娓道来的讲故事风格：亲切平和，像给朋友讲述一段往事，多用口语化短句，拉近听众距离。",
    "lively": "轻快有趣的年轻化风格：节奏明快，可用一两个现代比喻帮助理解，但保持历史庄重底线，不戏说。",
}

# ---------- 宽高比：生成尺寸 + 渲染尺寸 + 字幕位置 ----------
RATIOS = {
    "16:9": {"weight": 3, "gen_w": 1280, "gen_h": 720,
             "out_w": 1920, "out_h": 1080, "sub_y_ratio": 0.85},
    # 9:16 出图易失真（SDXL 竖版比例不稳），暂禁用以保证成片质量；配置保留便于恢复
    "9:16": {"weight": 0, "gen_w": 720, "gen_h": 1280,
             "out_w": 1080, "out_h": 1920, "sub_y_ratio": 0.83},
}

AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg")


def variant_path(story_id: str) -> str:
    return os.path.join(WORK_DIR, story_id, "variant.json")


def list_bgm() -> list:
    if not os.path.isdir(BGM_DIR):
        return []
    return sorted(f for f in os.listdir(BGM_DIR)
                  if f.lower().endswith(AUDIO_EXTS) and not f.startswith("."))


def _weighted_ratio() -> str:
    items = [(r, RATIOS[r]["weight"]) for r in RATIOS]
    total = sum(w for _, w in items)
    r = random.uniform(0, total)
    acc = 0
    for name, w in items:
        acc += w
        if r <= acc:
            return name
    return items[-1][0]


def _existing_combos() -> list:
    """扫描所有已有 variant，按目录时间序返回 (art_style, voice, narration)。"""
    combos = []
    if not os.path.isdir(WORK_DIR):
        return combos
    dirs = sorted(d for d in os.listdir(WORK_DIR)
                  if os.path.isdir(os.path.join(WORK_DIR, d)))
    for d in dirs:
        p = os.path.join(WORK_DIR, d, "variant.json")
        if os.path.exists(p):
            try:
                v = json.load(open(p, encoding="utf-8"))
                combos.append((v.get("art_style"), v.get("voice"), v.get("narration")))
            except Exception:
                pass
    return combos


def pick_variant(story_id: str, force_new: bool = False) -> dict:
    """生成或读取该故事的变体组合。force_new=True 时重新随机并覆盖。"""
    p = variant_path(story_id)
    if os.path.exists(p) and not force_new:
        return json.load(open(p, encoding="utf-8"))

    os.makedirs(os.path.dirname(p), exist_ok=True)
    bgm_pool = list_bgm()
    for _ in range(20):
        art = random.choice(list(ART_STYLES))
        voice = random.choice(list(VOICES))
        narr = random.choice(list(NARRATIONS))
        if (art, voice, narr) not in _existing_combos():
            break
    variant = {
        "story_id": story_id,
        "art_style": art,
        "voice": voice,
        "narration": narr,
        "ratio": _weighted_ratio(),
        "seed": random.randint(0, 2**31 - 1),
        "bgm": random.choice(bgm_pool) if bgm_pool else None,
        "bgm_volume": round(random.uniform(0.12, 0.20), 3),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    with open(p, "w", encoding="utf-8") as f:
        json.dump(variant, f, ensure_ascii=False, indent=2)
    return variant


def load_variant(story_id: str) -> dict:
    """读取；不存在则生成。"""
    return pick_variant(story_id)


def describe(variant: dict) -> str:
    art = ART_STYLES.get(variant.get("art_style"), {})
    vc = VOICES.get(variant.get("voice"), {})
    narr = NARRATIONS.get(variant.get("narration"), "")
    narr_name = narr.split("风格")[0] if narr else "?"
    return (f"[变体] 画风={art.get('name', '?')} | 音色={vc.get('name', '?')} "
            f"| 解说={narr_name} | 比例={variant.get('ratio')} "
            f"| 种子={variant.get('seed')} | BGM={variant.get('bgm') or '无'}"
            f" | BGM音量={variant.get('bgm_volume', 0.15)}")


if __name__ == "__main__":
    sid = sys.argv[1] if len(sys.argv) > 1 else "s001"
    v = pick_variant(sid, force_new="--force" in sys.argv)
    print(describe(v))
    print(json.dumps(v, ensure_ascii=False, indent=2))
