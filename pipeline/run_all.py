#!/usr/bin/env python3
"""循环执行 stories.json 中所有未完成的故事，每次一个，失败跳过。

用法: python3 pipeline/run_all.py [story_id_prefix...]
状态: 复用 tasks.json（main.py 维护），已 success 的故事自动跳过。
"""
import json
import subprocess
import sys
import time


def load_tasks() -> dict:
    try:
        with open("tasks.json", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def main() -> None:
    stories = json.load(open("stories.json", encoding="utf-8"))
    tasks = load_tasks()

    # 可选参数过滤：只跑指定 id
    filters = [a for a in sys.argv[1:] if not a.startswith("-")]

    for story in stories:
        sid = story["id"]
        if filters and sid not in filters:
            continue
        if tasks.get(sid, {}).get("status") == "success":
            print(f"[run_all] {sid} 已完成，跳过")
            continue
        print(f"[run_all] === 开始 {sid} {story['title']} ===")
        t0 = time.time()
        proc = subprocess.run([sys.executable, "pipeline/main.py", sid])
        if proc.returncode == 0:
            print(f"[run_all] {sid} 完成，耗时 {time.time() - t0:.0f}s")
        else:
            print(f"[run_all] {sid} 失败，跳过（状态已记录）")
        tasks = load_tasks()  # 刷新状态

    print("[run_all] 全部执行完毕")


if __name__ == "__main__":
    main()
