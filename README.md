# 文言文历史故事自动短视频生成系统 / Classical Chinese stories → narrated short videos, fully automated.

文本解析 → 脚本改写 → 配音 → 画面生成 → 剪辑合成 → 成片输出，内置画风/音色/解说风格/BGM 随机组合引擎，避免批量成片雷同。

## 架构

```
stories.json（素材库 74 条）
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
output/<id>_<标题>.mp4（1920x1080）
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
- `webui/server.mjs` + `webui/index.html` — 本地 Web 面板（任务列表 / 一键开跑 / 日志 / 成片与中间产物在线浏览）
- `skills/chinese-history-stories/` — 素材库生成技能（随机选典籍故事 + 追加校验脚本）
- `stories.json` — 素材库（文言文原文）
- `tasks.json` — 任务状态库（pending/processing/success/failed）
- `bgm/` — BGM 素材池（丢入音频文件即自动入池）
- `work/<id>/` — 中间产物（script.json / voice.wav / subtitle.srt / scenes/ / variant.json）
- `output/` — 成片

## 配置（.env）

项目根目录创建 `.env`（已加入 `.gitignore`，不会入库）：

```bash
DEEPSEEK_KEY=你的 DeepSeek API Key
DEEPSEEK_BASE=https://api.deepseek.com
MODEL=deepseek-v4-flash
MAX_RETRIES=3
```

流水线启动时自动读取，不再需要改动代码。缺少 `DEEPSEEK_KEY` 时 `llm_story.py` 会给出明确报错。

## WebUI 面板

浏览器里管理任务、看日志、在线播放成片和浏览每集中间产物：

```bash
node webui/server.mjs            # 默认 http://127.0.0.1:3005
PORT=3006 node webui/server.mjs  # 换端口
```

面板功能：任务状态与变体组合一览；「跑剩余 / 跑全部 / 跑单个」一键启动；实时日志；成片在线播放；每集详情里可查看文言文原文、场景图、口播稿 JSON、字幕 SRT、人声音频。

<!-- screenshots -->
| WebUI 面板 |
| --- |
| ![WebUI 面板](webui/index.png) |
<!-- /screenshots -->

## 素材库扩充（chinese-history-stories 技能）

本项目自带 `chinese-history-stories` **项目级技能**（Codex / Claude / opencode 在本项目内均可调用）：从中国古代典籍随机选取文言文短篇，按 `stories.json` 格式生成并**追加**到素材库（不会覆盖已有条目）。

默认规则（可在调用时覆盖）：

- 每批 12 条，按 5 大类顺序取 **4/2/2/3/1**：正史 4 / 编年体 2 / 笔记杂史 2 / 古典小说 3 / 其他史料 1
- 典籍轮换，同一本书每批最多 2 条；小说类默认参与，并在汇报中如实标注为演义/小说
- 原文必须忠实典籍（不确定时搜索核实），并与所有历史批次去重

调用方式：

```bash
# 在任意工具中直接说「随机选 12 个故事加入 stories.json」即可自动触发技能

# 或手动运行技能脚本（追加 + 校验）：
python3 skills/chinese-history-stories/scripts/add_stories.py new_entries.json --dry-run  # 先预览
python3 skills/chinese-history-stories/scripts/add_stories.py new_entries.json           # 正式追加
```

技能是**项目级技能**：只服务本项目、依赖本项目的 `stories.json` 与 ComfyUI 流水线，不是通用/全局技能。源码在 `skills/chinese-history-stories/`；项目内 `.agents/skills/` 与 `~/.agents/skills/chinese-history-stories` 都只是指向它的符号链接（Claude、opencode 用它在本项目中发现并调用技能）。全局那条是**有意保留**的入口提醒——它指向项目内文件，删掉它技能在本项目内照样生效。

## 快速开始

依赖：Python 3 + `openai` `edge-tts` `requests` `pillow` + FFmpeg + 本地 ComfyUI（127.0.0.1:8188）。

> ⚠️ 本机这些 Python 依赖装在 **miniconda** 里（`/Users/william.jiang/miniconda3/bin/python3`，也是 WebUI 自动探测到的那个）；PATH 上的 `/opt/homebrew/bin/python3` 没装依赖，直接跑 `python3 pipeline/main.py` 会 `ModuleNotFoundError`。批量跑建议显式用 miniconda 解释器。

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
| 画风 | 水墨国画 / 工笔重彩 / 木刻版画 / 电影感写实 / 古典写实 / 古典油画 / 国风古韵（4Guofeng4XL） | 各配 checkpoint + 步数/CFG/采样器 |
| 音色 | 男·纪录片 / 男·青年 / 男·新闻 / 男·浑厚 / 女·温柔 / 女·活泼 | edge-tts 中文音色 + 默认语速 |
| 解说风格 | 纪录片庄重 / 说书人 / 娓娓道来 / 轻快有趣 | 注入 LLM 口播稿 prompt |
| 宽高比 | 16:9（唯一启用；9:16 竖版出图易失真，已暂停，配置保留在 `RATIOS`） | 出图 1280x720，成片 1920x1080 |
| BGM | `bgm/` 目录随机选，音量 0.12–0.2 随机 | 循环 + 淡入淡出混音 |
| 种子 | 每集随机 | 同组合不同种子也可出不同画面 |

`variant.json` 字段：`art_style` / `voice` / `narration` / `ratio` / `seed` / `bgm` / `bgm_volume` / `created_at`。

## 扩展指南

- **加故事**：推荐用 `chinese-history-stories` 技能自动生成（见上文「素材库扩充」），或直接运行 `skills/chinese-history-stories/scripts/add_stories.py` 校验追加（自动编号 / 算字数 / 查重）。
- **加 BGM**：把 mp3/wav/m4a 丢进 `bgm/` 即自动进入随机池（推荐古风无版权素材）。
- **加画风**：`variants.py` 的 `ART_STYLES` 加条目，注意按 checkpoint 配参数：
  - SDXL-TURBO 类：4 步 / CFG 2 / euler+normal
  - Lightning 类：4–8 步 / CFG 1.5–2.5 / euler+normal
  - 常规 SDXL（juggernautXL、photon）：20–30 步 / CFG 5–7 / dpmpp_2m+karras
  - `tail` 为画风 prompt 后缀，拼接在 LLM 输出的内容描述之后
- **加音色**：`VOICES` 加条目（edge-tts 音色名 + 语速）。
- **加解说风格**：`NARRATIONS` 加条目，描述会注入 LLM 系统提示词。
- **调比例**：`RATIOS` 的 `weight` 控制随机权重；`gen_w/gen_h` 出图尺寸、`out_w/out_h` 成片尺寸、`sub_y_ratio` 字幕位置。
- **LLM 配置**：接口、模型、Key 通过项目根 `.env` 配置（见上文「配置（.env）」），不要硬编码密钥。

## 已知注意点

- `tasks.json` 中 `success` 的任务会被跳过；重跑需手动删除对应条目。
- 9:16 已停用：SDXL 竖版比例出图易失真，统一用 16:9；想恢复时把 `RATIOS["9:16"]["weight"]` 改回大于 0。
- 画面常识约束：`variants.py` 的 `NEGATIVE_BASE` 已加入「现代服饰 / 现代妆容 / 西方面孔」等负向词，LLM 分镜 prompt 也禁止现代物品与西方面孔；仍出现异常时优先检查这两处。
- 画风/比例/内容变化时 `comfyui_gen.py` 会自动清空旧图重出（凭 `scenes/.meta.json` 签名判断）。
- 出图耗时（本机实测）：4–6 步画风约 20–55 秒/张，25 步画风（油画/电影感/国风古韵）约 100–150 秒/张；单集总耗时 138–934 秒，主要看随机到哪档画风。
- 合成垫乐（`bgm/synth_*.mp3`）为兜底音色，真实素材入池后随机优先级相同。
- ComfyUI 未启动时 `comfyui_gen.py` 会报错退出，任务状态记为 `failed`，修复后可重跑。

## 测试记录

- s001–s007：旧版单一样式（水墨竖屏 9:16）全链路跑通，s007 韩信胯下之辱为油画 + 男·青年 + 娓娓道来 + 9:16 + 徵调慢板 BGM（约 12 分钟）。这 7 集的场景图仍是 720x1280 竖版、没有 `variant.json` / `scenes/.meta.json`（变体引擎之前的产物）
- s008 毛遂自荐：古典写实 + 女·活泼 + 娓娓道来 + 16:9 + 商调慢板 BGM（约 5 分钟）
- s009–s040：变体引擎批次（随机组合画风/音色/解说/BGM），全部 success，每集约 5–16 分钟
- s041–s074：全批 34 集（含素材库新增的 12 条）跑通，**74/74 success**；34 集共 237 分钟，平均 418s/集（最快 s070 138s，最慢 s060 934s）
  - 过程中 s044 撞到一次 DeepSeek 瞬时 402（余额正常，直连复测均成功），收尾补跑通过；LLM 另有 7 次单次尝试失败（JSON 解析 / 402）全部靠重试自愈，3 集触发分句兜底（s042 89% / s045 59% / s046 55%）
  - 产出核查：74 集共 **420 张场景图**，每集图片数与 `script.json` 场景数一致；除 s001–s007 旧版竖屏外均为 1280x720，且与当前 `variant.json` / `script.json` 的签名一致（不是旧图）
