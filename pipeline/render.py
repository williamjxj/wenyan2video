#!/usr/bin/env python3
"""Phase 4: scenes + voice + BGM + subtitle -> mp4 (FFmpeg)

- 比例由 variant.json 的 ratio 决定（16:9 -> 1920x1080，9:16 -> 1080x1920）
- BGM 从 bgm/ 随机选（variant.json 记录），音量 0.12-0.2，循环 + 淡入淡出混音
- 每个场景按句子字符数比例分配时长，zoompan 缓慢推拉运镜（Ken Burns）
- 字幕：PIL 预渲染透明 PNG + ffmpeg overlay（本机 ffmpeg 无 libass/drawtext）
"""
import json
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

from variants import RATIOS, load_variant

FPS = 30
FONT_FILE = "/System/Library/Fonts/Supplemental/Songti.ttc"
FONT_SIZE = 42
MAX_LINE_CHARS = 22      # 每行最多字数（自动换行）


def ffprobe_duration(path: str) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def scene_durations(script: dict, total: float) -> list:
    """按句子字符数比例把音频总时长分配给各场景。"""
    all_sentences = [s for sc in script["scenes"] for s in sc["sentences"]]
    total_chars = sum(len(s) for s in all_sentences) or 1
    durations = []
    for sc in script["scenes"]:
        chars = sum(len(s) for s in sc["sentences"])
        durations.append(total * chars / total_chars)
    return durations


def zoompan_filter(i: int, dur: float, w: int, h: int) -> str:
    n = max(int(round(dur * FPS)), 2)
    if i % 2 == 0:
        z = "min(1.0+0.0008*on,1.12)"   # 推近
    else:
        z = "max(1.12-0.0008*on,1.0)"   # 拉远
    x = "iw/2-(iw/zoom/2)"
    y = "ih/2-(ih/zoom/2)"
    return (f"zoompan=z='{z}':d={n}:x='{x}':y='{y}'"
            f":s={w}x{h}:fps={FPS}")


def parse_srt(srt_path: str) -> list:
    """解析 SRT -> [(start_s, end_s, text), ...]"""
    events = []
    with open(srt_path, encoding="utf-8") as f:
        blocks = f.read().strip().split("\n\n")
    for block in blocks:
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if len(lines) < 3:
            continue
        timing = lines[1]
        start, end = timing.split("-->")
        text = "".join(lines[2:])

        def to_sec(t: str) -> float:
            h, m, s = t.strip().replace(",", ".").split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
        events.append((to_sec(start), to_sec(end), text))
    return events


def wrap_text(text: str, max_chars: int) -> list:
    """按字数折行（中文场景）。"""
    lines = []
    while len(text) > max_chars:
        cut = max_chars
        lines.append(text[:cut])
        text = text[cut:]
    lines.append(text)
    return lines


def render_subtitle_png(text: str, path: str, font_size: int = FONT_SIZE) -> None:
    """渲染字幕为透明 PNG（白字黑边，自动换行居中）。"""
    font = ImageFont.truetype(FONT_FILE, font_size)
    lines = wrap_text(text, MAX_LINE_CHARS)
    line_h = font_size + 12
    max_w = max(font.getbbox(l)[2] for l in lines)
    img_w, img_h = max_w + 40, line_h * len(lines) + 20
    img = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        bbox = font.getbbox(line)
        x = (img_w - bbox[2]) // 2
        y = 10 + i * line_h
        draw.text((x, y), line, font=font, fill=(255, 255, 255, 255),
                  stroke_width=3, stroke_fill=(0, 0, 0, 220))
    img.save(path)


def main() -> None:
    story_id = sys.argv[1] if len(sys.argv) > 1 else "s001"
    workdir = f"work/{story_id}"
    script = json.load(open(f"{workdir}/script.json", encoding="utf-8"))
    scenes = script["scenes"]
    audio = f"{workdir}/voice.wav"
    srt = f"{workdir}/subtitle.srt"
    sub_dir = f"{workdir}/subs"
    os.makedirs(sub_dir, exist_ok=True)
    os.makedirs("output", exist_ok=True)
    out = f"output/{story_id}_{script['title']}.mp4"

    variant = load_variant(story_id)
    ratio = RATIOS[variant["ratio"]]
    W, H = ratio["out_w"], ratio["out_h"]
    SUB_Y = int(H * ratio["sub_y_ratio"])
    bgm_name = variant.get("bgm")
    bgm_path = os.path.join("bgm", bgm_name) if bgm_name else None
    bgm_vol = variant.get("bgm_volume", 0.15)
    if bgm_path and not os.path.exists(bgm_path):
        print(f"[render] BGM 文件不存在，跳过 BGM: {bgm_path}")
        bgm_path = None

    total = ffprobe_duration(audio)
    durations = scene_durations(script, total)
    print(f"[render] 音频 {total:.1f}s，{len(scenes)} 个场景，输出 {W}x{H}")

    # 1. 场景视频（zoompan）
    inputs, filters = [], []
    for i in range(len(scenes)):
        img = f"{workdir}/scenes/scene_{i:03d}.png"
        if not os.path.exists(img):
            print(f"[render] 缺少图片 {img}", file=sys.stderr)
            sys.exit(1)
        inputs += ["-i", img]
        filters.append(f"[{i}:v]{zoompan_filter(i, durations[i], W, H)}[v{i}]")

    concat_in = "".join(f"[v{i}]" for i in range(len(scenes)))
    filters.append(f"{concat_in}concat=n={len(scenes)}:v=1:a=0[outv]")

    # 2. 字幕 overlay
    events = parse_srt(srt)
    prev = "outv"
    for idx, (start, end, text) in enumerate(events):
        png = f"{sub_dir}/sub_{idx:02d}.png"
        render_subtitle_png(text, png)
        inputs += ["-i", png]
        tag = f"s{idx}" if idx < len(events) - 1 else "vout"
        filters.append(
            f"[{prev}][{len(scenes) + idx}:v]overlay=x=(W-w)/2:y={SUB_Y - 40}:"
            f"enable='between(t,{start:.3f},{end:.3f})'[{tag}]"
        )
        prev = tag

    # 3. 音频：BGM 混音（循环 + 淡入淡出 + 压低音量）
    voice_idx = len(scenes) + len(events)
    if bgm_path:
        inputs += ["-stream_loop", "-1", "-i", bgm_path]
        bgm_idx = voice_idx
        voice_idx += 1
        filters.append(f"[{bgm_idx}:a]volume={bgm_vol},afade=t=in:st=0:d=2[bgm_a]")
        if total > 8:
            filters.append(f"[bgm_a]afade=t=out:st={total - 3:.2f}:d=3[bgm_b]")
            bgm_tag = "bgm_b"
        else:
            bgm_tag = "bgm_a"
        # amix 默认按输入数衰减（各 0.5），volume=2 补偿人声，BGM 保持 bgm_vol
        filters.append(
            f"[{voice_idx}:a][{bgm_tag}]amix=inputs=2:duration=first:"
            f"dropout_transition=0,volume=2.0[aout]"
        )
        print(f"[render] BGM: {bgm_name} (音量 {bgm_vol})")
    else:
        filters.append(f"[{voice_idx}:a]anull[aout]")
        print("[render] 无 BGM")

    # 4. 合成命令
    cmd = ["ffmpeg", "-y"]
    cmd += inputs
    cmd += ["-i", audio]
    cmd += ["-filter_complex", ";".join(filters)]
    cmd += ["-map", "[vout]", "-map", "[aout]"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-pix_fmt", "yuv420p", "-r", str(FPS)]
    cmd += ["-c:a", "aac", "-b:a", "192k"]
    cmd += ["-shortest", out]

    print(f"[render] FFmpeg 合成中（{sum(durations):.1f}s 视频）...")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stderr[-2500:], file=sys.stderr)
        sys.exit(1)
    print(f"[render] 已输出 {out}（{ffprobe_duration(out):.1f}s）")


if __name__ == "__main__":
    main()
