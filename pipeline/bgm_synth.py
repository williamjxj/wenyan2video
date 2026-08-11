#!/usr/bin/env python3
"""古风垫乐合成器：为 bgm/ 池生成五声音阶琶音垫乐（兜底素材）。

4 调式 × 2 速度 = 8 段，输出 bgm/synth_<name>.mp3。
真实素材直接丢进 bgm/ 目录即可自动进入候选池。

用法: python3 pipeline/bgm_synth.py [--force]
"""
import math
import os
import struct
import subprocess
import sys
import wave

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BGM_DIR = os.path.join(BASE, "bgm")
SR = 22050

MIDI = {"C4": 60, "D4": 62, "E4": 64, "G4": 67, "A4": 69,
        "G3": 55, "A3": 57, "C5": 72, "D5": 74, "E5": 76}

SCALES = {
    "gong_c":  ["C4", "D4", "E4", "G4", "A4", "C5"],   # 宫调式
    "shang_d": ["D4", "E4", "G4", "A4", "C5", "D5"],   # 商调式
    "zhi_g":   ["G3", "A3", "C4", "D4", "E4", "G4"],   # 徵调式
    "yu_a":    ["A3", "C4", "D4", "E4", "G4", "A4"],   # 羽调式
}

# 琶音 pattern：音阶索引序列 + 每音时长（秒）
PATTERNS = {
    "slow": ([0, 2, 4, 5, 4, 2, 0, 1], 0.5),
    "fast": ([0, 2, 1, 3, 2, 4, 3, 5, 4, 3, 2, 1], 0.25),
}


def freq(note: str) -> float:
    return 440.0 * 2 ** ((MIDI[note] - 69) / 12)


def tone(f: float, dur: float) -> list:
    """单音符：正弦 + 二次泛音 + 起落包络。"""
    n = int(SR * dur)
    out = []
    for i in range(n):
        t = i / SR
        env = min(1.0, t / 0.05) * min(1.0, (dur - t) / 0.15)
        if env <= 0:
            out.append(0.0)
            continue
        s = math.sin(2 * math.pi * f * t) + 0.3 * math.sin(4 * math.pi * f * t)
        out.append(s * 0.28 * env)
    return out


def synth_track(scale_name: str, pattern_name: str, seconds: float = 45.0) -> list:
    scale = SCALES[scale_name]
    seq, step = PATTERNS[pattern_name]
    n = int(SR * seconds)
    track = [0.0] * n
    root_f = freq(scale[0]) / 2  # 低八度根音垫底
    t = 0.0
    idx = 0
    while t < seconds:
        start = int(t * SR)
        note = scale[seq[idx % len(seq)]]
        for i, s in enumerate(tone(freq(note), step)):
            if start + i < n:
                track[start + i] += s
        if int(t) % 8 == 0:  # 每 8 秒叠一次低音根音
            bass = tone(root_f, min(4.0, seconds - t))
            for i, s in enumerate(bass):
                if start + i < n:
                    track[start + i] += s * 0.6
        t += step
        idx += 1
    return track


def add_echo(track: list, delay: float = 0.45, decay: float = 0.3) -> None:
    d = int(SR * delay)
    for i in range(len(track) - d):
        track[i + d] += track[i] * decay


def fade(track: list, fin: float = 3.0, fout: float = 3.0) -> None:
    n = len(track)
    fi, fo = int(fin * SR), int(fout * SR)
    for i in range(fi):
        track[i] *= i / fi
    for i in range(fo):
        track[n - 1 - i] *= i / fo


def to_wav(track: list, wav_path: str) -> None:
    import array
    arr = array.array("h")
    for s in track:
        v = max(-1.0, min(1.0, s))
        arr.append(int(v * 32000))
    with wave.open(wav_path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(arr.tobytes())


def main() -> None:
    force = "--force" in sys.argv
    os.makedirs(BGM_DIR, exist_ok=True)
    for scale_name in SCALES:
        for pat_name in PATTERNS:
            name = f"synth_{scale_name}_{pat_name}.mp3"
            out = os.path.join(BGM_DIR, name)
            if os.path.exists(out) and not force:
                print(f"[bgm_synth] {name} 已存在，跳过")
                continue
            print(f"[bgm_synth] 合成 {name} ...")
            track = synth_track(scale_name, pat_name)
            add_echo(track)
            fade(track)
            tmp_wav = os.path.join(BGM_DIR, "_tmp.wav")
            to_wav(track, tmp_wav)
            subprocess.run(
                ["ffmpeg", "-y", "-i", tmp_wav, "-codec:a", "libmp3lame",
                 "-q:a", "5", out],
                capture_output=True, check=True,
            )
            os.remove(tmp_wav)
    print("[bgm_synth] 完成")


if __name__ == "__main__":
    main()
