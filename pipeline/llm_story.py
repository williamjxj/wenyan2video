#!/usr/bin/env python3
"""Phase 1: 文言文 -> 短视频脚本 JSON (DeepSeek)

输入: stories.json 中一个故事
输出: work/<story_id>/script.json
  {
    "title": str,
    "voice_script": str,          # 完整口播稿（白话，句号分隔）
    "scenes": [                   # 每个画面对应若干句子
      {"sentences": [str], "prompt": str}   # prompt 为纯内容描述，画风由出图端拼接
    ],
    "douyin_title": str,
    "xiaohongshu_note": str
  }

解说风格（纪录片/说书人/娓娓道来/轻快）由 variant.json 的 narration 决定。
"""
import json
import math
import os
import re
import sys
import time

from openai import OpenAI

from variants import NARRATIONS, load_variant


def load_dotenv(path: str = ".env") -> None:
    """极简 .env 加载（不依赖 python-dotenv）：KEY=VALUE，已存在的环境变量优先。

    支持空行、# 注释、可选的引号包裹；不做变量插值。
    """
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


load_dotenv()

DEEPSEEK_KEY = os.environ.get("DEEPSEEK_KEY", "").strip()
DEEPSEEK_BASE = os.environ.get("DEEPSEEK_BASE", "https://api.deepseek.com").strip()
MODEL = os.environ.get("MODEL", "deepseek-v4-flash").strip()
MAX_RETRIES = int(os.environ.get("MAX_RETRIES", "3").strip())


def build_system_prompt(narration: str) -> str:
    return f"""你是一位资深历史短视频编导，擅长把文言文古籍故事改写成适合短视频口播的现代中文解说稿。
你的输出必须是一个合法的 JSON 对象，不要输出任何 JSON 以外的文字。

本集口播风格要求：{narration}

JSON 结构：
{{
  "title": "故事标题",
  "voice_script": "完整口播稿，严格遵循上述风格要求。总时长控制在60-100秒（中文口播约每秒4-5字，即300-450字）。句子之间用句号分隔，不使用分号。",
  "scenes": [
    {{
      "sentences": ["属于本画面的口播句子，尽量逐字照抄 voice_script，可微调标点，不可改写内容"],
      "prompt": "英文画面内容描述，只描述画面主体、动作、环境、情绪，例如 'a general in armor standing at a military camp gate at dawn, soldiers on guard, horses nearby'。严禁出现任何画风或媒介词汇（painting、ink、photo、oil、style 等一律禁止），严禁出现现代物品与文字。人物必须是中国古代人形象：古装（汉服/冠服）、传统发髻或冠帽，禁止现代妆容、现代发型、西方面孔与现代服饰。"
    }}
  ],
  "douyin_title": "抖音标题，含2-3个话题标签",
  "xiaohongshu_note": "小红书笔记文案，3-5行"
}}

硬性要求：
1. voice_script 的所有句子应尽量被 scenes 的 sentences 完整覆盖，顺序一致，不重不漏
2. scenes 数量 4-6 个，每个场景收录 1-3 个句子
3. 忠实于原文史实，不虚构细节
4. 每个场景的画面内容必须与对应句子语义一致"""


def build_user_prompt(story: dict) -> str:
    return f"""故事ID：{story['id']}
标题：{story['title']}
出处：{story['source']}
文言文原文：
{story['original_text']}

请按系统要求输出 JSON。"""


def clean_json(raw: str):
    """清洗 LLM 输出，尽力提取合法 JSON。"""
    if not raw:
        return None
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(raw[start:end + 1])
        except json.JSONDecodeError:
            pass
    return None


def split_sentences(text: str) -> list:
    return [s.strip() for s in re.split(r"[。！？；;]", text) if s.strip()]


def validate_and_fix(data: dict) -> dict:
    """校验结构；scenes 句子覆盖不足时自动按比例重建（兜底，保证流水线稳定）。"""
    for key in ("title", "voice_script", "scenes"):
        if key not in data:
            raise ValueError(f"缺少字段: {key}")
    if not isinstance(data["scenes"], list) or not data["scenes"]:
        raise ValueError("scenes 必须是非空列表")
    for sc in data["scenes"]:
        if not sc.get("prompt"):
            raise ValueError("scene 缺少 prompt")

    script_sentences = split_sentences(data["voice_script"])
    if not script_sentences:
        raise ValueError("voice_script 为空或无法切分句子")

    scene_sentences = []
    for sc in data["scenes"]:
        scene_sentences.extend(s.strip() for s in sc.get("sentences", []) if s.strip())

    covered = sum(
        1 for s in script_sentences
        if any(s in ss or ss in s for ss in scene_sentences)
    )
    coverage = covered / len(script_sentences)

    if coverage < 0.9:
        print(f"[llm] 句子覆盖率仅 {coverage:.0%}，自动按场景数量均分句子（保留各场景 prompt）")
        n = len(data["scenes"])
        per = math.ceil(len(script_sentences) / n)
        for i, sc in enumerate(data["scenes"]):
            sc["sentences"] = script_sentences[i * per:(i + 1) * per]
    # 兜底均分可能因句子数 < 场景数产生空句子分镜，直接剔除，避免下游渲染空场景
    data["scenes"] = [sc for sc in data["scenes"] if sc.get("sentences")]
    if not data["scenes"]:
        raise ValueError("scenes 均无句子")
    return data


def llm_process_story(story: dict, narration: str) -> dict:
    if not DEEPSEEK_KEY:
        raise RuntimeError("未配置 DEEPSEEK_KEY：请在项目根目录的 .env 中填写后再运行")
    client = OpenAI(api_key=DEEPSEEK_KEY, base_url=DEEPSEEK_BASE)
    system = build_system_prompt(narration)
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": build_user_prompt(story)},
                ],
                temperature=0.6,
                response_format={"type": "json_object"},
            )
            raw = resp.choices[0].message.content
            data = clean_json(raw)
            if data is None:
                raise ValueError("JSON 解析失败")
            data = validate_and_fix(data)
            return data
        except Exception as e:
            print(f"[llm] 第 {attempt} 次尝试失败: {e}", file=sys.stderr)
            if attempt < MAX_RETRIES:
                time.sleep(2 * attempt)
    raise RuntimeError(f"LLM 处理失败，{MAX_RETRIES} 次重试耗尽")


def main() -> None:
    story_id = sys.argv[1] if len(sys.argv) > 1 else "s001"
    stories = json.load(open("stories.json", encoding="utf-8"))
    story = next((s for s in stories if s["id"] == story_id), None)
    if story is None:
        print(f"[llm] 未找到故事 {story_id}", file=sys.stderr)
        sys.exit(1)

    variant = load_variant(story_id)
    narration = NARRATIONS.get(variant.get("narration", "documentary"),
                               NARRATIONS["documentary"])

    os.makedirs(f"work/{story_id}", exist_ok=True)
    result = llm_process_story(story, narration)
    out = f"work/{story_id}/script.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"[llm] 已保存 {out}")
    print(f"[llm] 解说风格: {narration.split('风格')[0]}")
    print(f"[llm] scenes: {len(result['scenes'])} 个 | 口播字数: {len(result['voice_script'])}")


if __name__ == "__main__":
    main()
