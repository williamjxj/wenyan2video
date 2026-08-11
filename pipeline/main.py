#!/usr/bin/env python3
"""Phase 5: 主控调度 — 一个故事走完整条流水线

用法: python3 pipeline/main.py [story_id] [--skip-llm] [--skip-tts] [--skip-comfy] [--skip-render]
状态记录: tasks.json（id -> status: pending/processing/success/failed + 时间 + 错误）
首步生成/读取该故事的变体组合（画风×音色×解说风格×比例×BGM），见 work/<id>/variant.json
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime

from variants import describe, load_variant

STAGES = [
    ("llm", "pipeline/llm_story.py"),
    ("tts", "pipeline/tts_gen.py"),
    ("comfy", "pipeline/comfyui_gen.py"),
    ("render", "pipeline/render.py"),
]

TASKS_FILE = "tasks.json"


def load_tasks() -> dict:
    if os.path.exists(TASKS_FILE):
        with open(TASKS_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_tasks(tasks: dict) -> None:
    with open(TASKS_FILE, "w", encoding="utf-8") as f:
        json.dump(tasks, f, ensure_ascii=False, indent=2)


def mark(tasks: dict, story_id: str, status: str, error: str = "") -> None:
    tasks[story_id] = {
        "status": status,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "error": error,
    }
    save_tasks(tasks)


def main() -> None:
    args = sys.argv[1:]
    story_id = "s001"
    skips = set()
    i = 0
    while i < len(args):
        if args[i].startswith("--skip-"):
            skips.add(args[i][len("--skip-"):])
        elif not args[i].startswith("-"):
            story_id = args[i]
        i += 1

    tasks = load_tasks()
    if tasks.get(story_id, {}).get("status") == "success":
        print(f"[main] {story_id} 已完成，跳过。如需重跑请手动删除 tasks.json 中该条目。")
        return

    variant = load_variant(story_id)
    print(f"[main] {story_id} {describe(variant)}")

    mark(tasks, story_id, "processing")
    t0 = time.time()
    for stage, script in STAGES:
        if stage in skips:
            print(f"[main] 跳过 {stage}")
            continue
        print(f"[main] === {stage} ===")
        proc = subprocess.run([sys.executable, script, story_id])
        if proc.returncode != 0:
            mark(tasks, story_id, "failed", f"{stage} 失败 (exit {proc.returncode})")
            print(f"[main] {stage} 失败，已记录状态", file=sys.stderr)
            sys.exit(1)

    mark(tasks, story_id, "success")
    print(f"[main] {story_id} 全链路完成，耗时 {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
