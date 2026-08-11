# 文言文历史故事自动短视频生成系统

批量将文言文短篇史料（《史记》《世说新语》等）自动转化为短视频：**文本解析 → 脚本改写 → 配音 → 画面生成 → 剪辑合成 → 成片输出**。

核心特点：**变体引擎** — 每集随机组合 画风 × 音色 × 解说风格 × 宽高比 × BGM，避免批量生成的视频呆板雷同。

## 架构

```
stories.json（素材库 16 条）
    │
    ▼
run_all.py ──► main.py（主控调度，状态记录 tasks.json）
    │              │
    │              ├─ ① variants.py     变体引擎：随机组合并记录 variant.json
    │              ├─ ② llm_story.py    DeepSeek：文言文 → 口播稿/分镜/字幕/平台文案
    │              ├─ ③ tts_gen.py      edge-tts：口播合成 voice.wav + subtitle.srt
    │              ├─ ④ comfyui_gen.py  本地 ComfyUI：按画风/比例生成场景插图
    │              └─ ⑤ render.py       FFmpeg：图片运镜 + 人声 + BGM 混音 + 字幕烧录
    │
    ▼
output/<id>_<标题>.mp4（1920x1080 或 1080x1920）
```

## 目录结构

- `pipeline/variants.py` — 变体引擎（随机池配置 + variant.json 读写）
- `pipeline/main.py` — 单集主控（5 阶段调度 + 状态记录）
- `pipeline/run_all.py` — 批量循环执行未完成任务
- `pipeline/llm_story.py` — Phase 1：文言文转脚本 JSON（DeepSeek）
- `pipeline/tts_gen.py` — Phase 2：语音合成（edge-tts）
- `pipeline/comfyui_gen.py` — Phase 3：场景插图（ComfyUI API）
- `pipeline/render.py` — Phase 4：视频合成（FFmpeg）
- `pipeline/bgm_synth.py` — 古风垫乐合成器（BGM 池兜底素材）
- `pipeline/check_frames.py` — 抽帧质量检查工具
- `stories.json` — 素材库（文言文原文）
- `tasks.json` — 任务状态库（pending/processing/success/failed）
- `bgm/` — BGM 素材池（丢入音频文件即自动入池）
- `work/<id>/` — 中间产物（script.json / voice.wav / subtitle.srt / scenes/ / variant.json）
- `output/` — 成片

## 快速开始

依赖：Python 3 + `openai` `edge-tts` `requests` `pillow` + FFmpeg + 本地 ComfyUI（127.0.0.1:8188）。

```bash
# 跑单个故事全链路
python3 pipeline/main.py s009

# 批量跑指定故事
python3 pipeline/run_all.py s009 s010 s011

# 跑所有未完成的故事
python3 pipeline/run_all.py

# 跳过某些阶段（如只重新渲染）
python3 pipeline/main.py s009 --skip-llm --skip-tts --skip-comfy

# 查看某故事的随机组合，或强制重选组合
python3 pipeline/variants.py s009
python3 pipeline/variants.py s009 --force

# 重新合成 BGM 垫乐
python3 pipeline/bgm_synth.py --force
```

## 变体引擎

每集开跑时，`variants.py` 从以下池中随机组合（连续两集不完全重复），记录到 `work/<id>/variant.json`：

| 维度 | 池 | 说明 |
|---|---|---|
| 画风 | 水墨国画 / 工笔重彩 / 木刻版画 / 电影感写实 / 古典写实 / 古典油画 | 各配 checkpoint + 步数/CFG/采样器 |
| 音色 | 男·纪录片 / 男·青年 / 男·新闻 / 男·浑厚 / 女·温柔 / 女·活泼 | edge-tts 中文音色 + 默认语速 |
| 解说风格 | 纪录片庄重 / 说书人 / 娓娓道来 / 轻快有趣 | 注入 LLM 口播稿 prompt |
| 宽高比 | 16:9（权重 3，主力）/ 9:16（权重 1） | 出图 1280x720/720x1280，成片 1920x1080/1080x1920 |
| BGM | `bgm/` 目录随机选，音量 0.12–0.2 随机 | 循环 + 淡入淡出混音 |
| 种子 | 每集随机 | 同组合不同种子也可出不同画面 |

`variant.json` 字段：`art_style` / `voice` / `narration` / `ratio` / `seed` / `bgm` / `bgm_volume` / `created_at`。

## 扩展指南

- **加故事**：`stories.json` 追加条目，`id` 唯一、`original_text` 为文言文原文、`word_count` 用于筛选。
- **加 BGM**：把 mp3/wav/m4a 丢进 `bgm/` 即自动进入随机池（推荐古风无版权素材）。
- **加画风**：`variants.py` 的 `ART_STYLES` 加条目，注意按 checkpoint 配参数：
  - SDXL-TURBO 类：4 步 / CFG 2 / euler+normal
  - Lightning 类：4–8 步 / CFG 1.5–2.5 / euler+normal
  - 常规 SDXL（juggernautXL、photon）：20–30 步 / CFG 5–7 / dpmpp_2m+karras
  - `tail` 为画风 prompt 后缀，拼接在 LLM 输出的内容描述之后
- **加音色**：`VOICES` 加条目（edge-tts 音色名 + 语速）。
- **加解说风格**：`NARRATIONS` 加条目，描述会注入 LLM 系统提示词。
- **调比例**：`RATIOS` 的 `weight` 控制随机权重；`gen_w/gen_h` 出图尺寸、`out_w/out_h` 成片尺寸、`sub_y_ratio` 字幕位置。
- **LLM 配置**：`llm_story.py` 顶部修改模型/接口（当前硬编码 DeepSeek key，建议改为环境变量）。

## 已知注意点

- `tasks.json` 中 `success` 的任务会被跳过；重跑需手动删除对应条目。
- 画风/比例/内容变化时 `comfyui_gen.py` 会自动清空旧图重出（凭 `scenes/.meta.json` 签名判断）。
- 25 步画风（油画/电影感）出图约 90 秒/张，4–6 步画风约 30–40 秒/张；批量任务耗时取决于随机到的画风。
- 合成垫乐（`bgm/synth_*.mp3`）为兜底音色，真实素材入池后随机优先级相同。
- ComfyUI 未启动时 `comfyui_gen.py` 会报错退出，任务状态记为 `failed`，修复后可重跑。

## 测试记录

- s001–s006：旧版单一样式（水墨竖屏 9:16）全链路跑通
- s007 韩信胯下之辱：油画 + 男·青年 + 娓娓道来 + 9:16 + 徵调慢板 BGM（约 12 分钟）
- s008 毛遂自荐：古典写实 + 女·活泼 + 娓娓道来 + 16:9 + 商调慢板 BGM（约 5 分钟）
