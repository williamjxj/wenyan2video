#!/usr/bin/env python3
"""向 wenyan2video 项目根目录的 stories.json 追加故事条目（校验 + 自动编号）。

本脚本只服务于 wenyan2video 项目（项目级技能，非通用/全局技能）；默认路径
./stories.json 即项目根素材库，需以项目根为 cwd 运行。

用法:
  python3 skills/chinese-history-stories/scripts/add_stories.py <new_entries.json> [stories.json] [--dry-run]

  <new_entries.json>  新条目 JSON 数组；传 `-` 从 stdin 读取
  [stories.json]      素材库路径，默认 ./stories.json（项目根目录）
  --dry-run           只校验并打印结果，不写文件

自动完成:
  - 分配下一个 id（s###，编号宽度与现有条目对齐）
  - 计算 word_count = len(original_text)
  - 校验必填字段、重复 id / 标题 / 原文
  - 保持原文件格式（ensure_ascii=False, indent=2）
"""
import argparse
import difflib
import json
import os
import re
import sys

REQUIRED = ("title", "source", "original_text")


def norm_text(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def load_json(path: str):
    if path == "-":
        return json.load(sys.stdin)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def next_id(existing: list, new: list) -> str:
    max_n, width = 0, 3
    for entry in list(existing) + list(new):
        m = re.fullmatch(r"s(\d+)", str(entry.get("id", "")))
        if m:
            digits = m.group(1)
            max_n = max(max_n, int(digits))
            width = max(width, len(digits))
    return f"s{max_n + 1:0{width}d}"


def main() -> int:
    ap = argparse.ArgumentParser(description="向 stories.json 追加并校验故事条目")
    ap.add_argument("entries", help="新条目 JSON 文件路径，或 `-` 读 stdin")
    ap.add_argument("stories", nargs="?", default="stories.json", help="素材库路径，默认 ./stories.json")
    ap.add_argument("--dry-run", action="store_true", help="只校验预览，不写文件")
    args = ap.parse_args()

    if os.path.exists(args.stories):
        existing = load_json(args.stories)
    else:
        existing = []
    if not isinstance(existing, list):
        print(f"[错误] {args.stories} 不是 JSON 数组", file=sys.stderr)
        return 1

    new = load_json(args.entries)
    if not isinstance(new, list):
        print("[错误] 新条目必须是 JSON 数组", file=sys.stderr)
        return 1

    errors = []
    existing_ids = {e.get("id") for e in existing if e.get("id")}
    existing_titles = {norm_text(e.get("title")) for e in existing if e.get("title")}
    existing_texts = [norm_text(e.get("original_text")) for e in existing if e.get("original_text")]
    existing_pairs = {
        (norm_text(e.get("source")), norm_text(e.get("title")))
        for e in existing
        if e.get("source") and e.get("title")
    }
    used_ids, used_titles, used_texts, used_pairs = set(), set(), [], set()

    for i, entry in enumerate(new):
        label = f"第 {i + 1} 条"
        if not isinstance(entry, dict):
            errors.append(f"{label}: 必须是对象")
            continue

        for field in REQUIRED:
            if not entry.get(field):
                errors.append(f"{label}: 缺少必填字段 {field}")

        text = entry.get("original_text", "")
        if text:
            nt = norm_text(text)
            if nt in existing_texts or nt in used_texts:
                errors.append(f"{label}: 原文与已有条目重复")
            else:
                for prev in list(existing_texts) + used_texts:
                    sm = difflib.SequenceMatcher(None, nt, prev, autojunk=False)
                    covered = sum(b.size for b in sm.get_matching_blocks())
                    if sm.ratio() >= 0.9 or (
                        len(nt) >= 30 and covered / len(nt) >= 0.85
                    ):
                        errors.append(f"{label}: 原文与已有条目高度相似（疑似同一故事）")
                        break
            used_texts.append(nt)

        title = entry.get("title", "")
        source = entry.get("source", "")
        if title:
            ntitle = norm_text(title)
            if ntitle in existing_titles or ntitle in used_titles:
                errors.append(f"{label}: 标题与已有条目重复")
            used_titles.add(ntitle)
        if title and source:
            pair = (norm_text(source), ntitle if title else "")
            if pair in existing_pairs or pair in used_pairs:
                errors.append(f"{label}: 同一出处下标题已存在")
            used_pairs.add(pair)

        sid = entry.get("id")
        if sid:
            if not re.fullmatch(r"s\d+", str(sid)):
                errors.append(f"{label}: id 格式应为 s###")
            elif sid in existing_ids or sid in used_ids:
                errors.append(f"{label}: id {sid} 已存在")
            used_ids.add(sid)

        if isinstance(text, str):
            n = len(text)
            if not 20 <= n <= 600:
                errors.append(f"{label}: 原文 {n} 字，建议 60–350 字（短视频口播适配）")

    if errors:
        print("校验未通过：", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    auto_id = next_id(existing, new)
    for entry in new:
        if not entry.get("id"):
            entry["id"] = auto_id
            auto_id = next_id(existing, new)
        entry["word_count"] = len(entry["original_text"])

    result = existing + new
    out = json.dumps(result, ensure_ascii=False, indent=2) + "\n"

    if args.dry_run:
        print(out)
        print(f"[dry-run] 将新增 {len(new)} 条，共 {len(result)} 条（未写入）")
        return 0

    with open(args.stories, "w", encoding="utf-8") as f:
        f.write(out)
    print(f"已追加 {len(new)} 条 -> {args.stories}（共 {len(result)} 条）")
    for entry in new:
        print(f"  {entry['id']} {entry['title']} | {entry['source']} | {entry['word_count']} 字")
    return 0


if __name__ == "__main__":
    sys.exit(main())
