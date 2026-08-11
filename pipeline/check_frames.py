#!/usr/bin/env python3
"""快速校验抽帧：检查字幕白色像素与画面饱和度。"""
from PIL import Image

for t in ["2s", "30s", "60s"]:
    img = Image.open(f"/tmp/frame_{t}.jpg").convert("RGB")
    w, h = img.size
    sub_region = img.crop((0, 1500, w, 1800))
    px = list(sub_region.getdata())
    white = sum(1 for r, g, b in px if r > 220 and g > 220 and b > 220)
    sat = sum(abs(max(p) - min(p)) for p in list(img.getdata())[::97]) / 1000
    print(f"{t}: {w}x{h} | 字幕区白色像素: {white} | 平均饱和度: {sat:.1f}")
