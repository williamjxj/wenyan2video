#!/usr/bin/env python3
"""Phase 2: script.json -> voice.wav + subtitle.srt (edge-tts)

时间轴策略：按句子字符数比例切分实际 TTS 音频总时长，天然对齐，不会错位。
音色与语速由 variant.json 的 voice 决定。
输出: work/<story_id>/voice.wav, work/<story_id>/subtitle.srt
"""
import asyncio
import json
import os
import re
import subprocess
import sys

import edge_tts

from variants import VOICES, load_variant


def split_sentences(text: str) -> list:
    parts = [s.strip() for s in re.split(r"[。！？]", text) if s.strip()]
    merged = []
    for p in parts:
        # 引号残句（以右引号开头）并入前一句，保持语义完整
        if p.startswith(('"', '"', '\u201d', '\u300d', '\u300f')) and merged:
            merged[-1] += p
        else:
            merged.append(p)
    return merged


def get_duration(wav: str) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", wav],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def format_srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(sentences: list, total_duration: float) -> str:
    """按字符数比例分配时间轴，生成 SRT。"""
    chars = [len(s) for s in sentences]
    total_chars = sum(chars)
    blocks = []
    cursor = 0.0
    for i, s in enumerate(sentences):
        seg = total_duration * chars[i] / total_chars
        start, end = cursor, cursor + seg
        cursor = end
        blocks.append(
            f"{i + 1}\n{format_srt_time(start)} --> {format_srt_time(end)}\n{s}\n"
        )
    return "\n".join(blocks)


async def synth(text: str, mp3_path: str, voice: str, rate: str) -> None:
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(mp3_path)


def main() -> None:
    story_id = sys.argv[1] if len(sys.argv) > 1 else "s001"
    workdir = f"work/{story_id}"
    script = json.load(open(f"{workdir}/script.json", encoding="utf-8"))
    voice_script = script["voice_script"]
    sentences = split_sentences(voice_script)

    variant = load_variant(story_id)
    vconf = VOICES.get(variant.get("voice", "yunjian"), VOICES["yunjian"])
    voice, rate = vconf["voice"], vconf["rate"]

    mp3 = f"{workdir}/voice.mp3"
    wav = f"{workdir}/voice.wav"
    srt = f"{workdir}/subtitle.srt"

    print(f"[tts] 音色 {voice} ({rate})，合成 {len(sentences)} 句，{len(voice_script)} 字...")
    asyncio.run(synth(voice_script, mp3, voice, rate))

    subprocess.run(
        ["ffmpeg", "-y", "-i", mp3, "-ar", "44100", "-ac", "1", wav],
        capture_output=True, check=True,
    )
    duration = get_duration(wav)
    print(f"[tts] 音频时长 {duration:.2f}s")

    srt_content = build_srt(sentences, duration)
    with open(srt, "w", encoding="utf-8") as f:
        f.write(srt_content)
    print(f"[tts] 已保存 {wav} / {srt}")


if __name__ == "__main__":
    main()
