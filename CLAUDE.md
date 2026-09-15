# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

文言文历史故事 → 短视频 的批量生成流水线。每个故事（`stories.json` 条目）走 5 个阶段：**变体选配 → LLM 脚本 → TTS 配音 → ComfyUI 出图 → FFmpeg 合成**。核心卖点是"变体引擎"：每集随机组合 画风×音色×解说风格×宽高比×BGM，避免批量成片呆板雷同。

## 常用命令

所有脚本都以**仓库根目录为 cwd** 运行（脚本内部用相对路径 `stories.json` / `work/` / `output/`）。依赖：Python 3 + `openai` `edge-tts` `requests` `pillow`，FFmpeg/ffprobe，以及运行中的本地 ComfyUI（`127.0.0.1:8188`）。

**用哪个 Python**：本机依赖装在 miniconda（`/Users/william.jiang/miniconda3/bin/python3`，WebUI 探测到的也是它）。PATH 上的 `/opt/homebrew/bin/python3` 没装依赖，直接 `python3 pipeline/main.py` 会 `ModuleNotFoundError`；批量跑请显式指定 miniconda 解释器（`run_all.py` 会用 `sys.executable` 把同一解释器传给各阶段子进程）。

```bash
# 单个故事全链路（自动选变体）
python3 pipeline/main.py s009

# 跳过部分阶段（如只重新渲染：已有脚本/音频/图片时）
python3 pipeline/main.py s009 --skip-llm --skip-tts --skip-comfy

# 批量：指定故事，或不带参数跑所有未完成故事
python3 pipeline/run_all.py s009 s010 s011
python3 pipeline/run_all.py

# 查看/强制重选某故事的变体组合
python3 pipeline/variants.py s009
python3 pipeline/variants.py s009 --force

# 只重出某一张场景图（测试画风用，第二参数为场景下标）
python3 pipeline/comfyui_gen.py s009 2

# 重新合成 BGM 垫乐（bgm/ 下的 synth_*.mp3 兜底素材）
python3 pipeline/bgm_synth.py --force
```

**重跑已完成的故事**：`tasks.json` 中 `success` 的条目会被跳过，需手动删除该条目再跑。`--force`（variants）只重选组合，不清任务状态。

## 架构与数据流

```
stories.json ──► main.py（主控，状态记入 tasks.json）
                   ├─ ① variants.py      写 work/<id>/variant.json（随机组合，全局去重）
                   ├─ ② llm_story.py     读 variant+stories → work/<id>/script.json
                   ├─ ③ tts_gen.py       读 script → work/<id>/voice.wav + subtitle.srt
                   ├─ ④ comfyui_gen.py   读 script → work/<id>/scenes/scene_000.png ...
                   └─ ⑤ render.py         拼图+运镜+人声+BGM+字幕 → output/<id>_<标题>.mp4
```

**`variants.py` 是全流水线的共享配置层**：`ART_STYLES`（画风池：checkpoint/步数/CFG/采样器/prompt 后缀）、`VOICES`（edge-tts 音色+语速）、`NARRATIONS`（解说风格，注入 LLM 提示词）、`RATIOS`（生成/输出尺寸+字幕位置）都被其他阶段模块 `from variants import ...` 复用。所有阶段的参数都从 `variant.json` 读取，**不要在各阶段里硬编码画风/音色/比例**——那是单一样式时代遗留的坑。

**阶段间是子进程编排**：`main.py` 用 `subprocess.run([sys.executable, script, story_id])` 串行调用各阶段脚本，自身只做状态记录和 `--skip-*` 过滤。每个阶段脚本是独立 CLI（`argv[1]` = story_id）。因为脚本以 `pipeline/main.py` 方式调用、`pipeline/` 在 `sys.path` 上，所以 `from variants import` 才能工作。

**阶段间数据契约**（`work/<id>/` 下的中间产物是唯一的交接物）：
- `script.json`：`{title, voice_script, scenes: [{sentences[], prompt}], douyin_title, xiaohongshu_note}`。`scenes[i].prompt` 是**纯内容描述**，画风后缀由出图端拼接 `style["tail"]`。
- 字幕时间轴：tts 和 render **都按句子字符数比例切分实际 TTS 音频总时长**（`tts_gen.py` 的 `build_srt`、`render.py` 的 `scene_durations`），天然对齐不会错位。改字幕逻辑要两处同步。

## 关键设计（读多处文件才看得出的约定）

- **幂等/缓存**：`main.py` 跳 `success`；`comfyui_gen.py` 跳过已存在的场景图；`bgm_synth.py` 跳过已存在的 mp3；`render.py` 遇缺图直接 exit(1)。
- **ComfyUI 重出判定**：`scenes/.meta.json` 记录 `{style, ratio, seed, prompts}` 签名，任一变化则清空 `scenes/` 重出。改了画风池/比例后旧图会自动失效。
- **变体去重**：`pick_variant` 扫描 `work/` 下所有 `variant.json`，避免 (画风, 音色, 解说) 三元组与已有集重复；比例按 `RATIOS[].weight` 加权随机（16:9 权重 3，9:16 权重 0 已停用——竖版出图易失真）。
- **LLM 容错链**：`llm_story.py` 强制 JSON 输出 + 清洗（去 code fence、截取首尾花括号）+ 校验；句子覆盖率 <90% 时自动按场景数均分句子兜底，保证流水线不中断。新增解说风格/改 prompt 注意维持这条容错。
- **字幕渲染**：本机 ffmpeg 无 libass/drawtext，`render.py` 用 PIL 预渲染透明 PNG（白字黑边）再 overlay。`FONT_FILE` 是 macOS 专属路径（`/System/Library/Fonts/Supplemental/Songti.ttc`），换平台需改。

## 已知坑与注意点

- `llm_story.py` 通过自定义 `load_dotenv()` 读取项目根 `.env` 的 `DEEPSEEK_KEY` / `DEEPSEEK_BASE` / `MODEL` / `MAX_RETRIES`（不依赖 python-dotenv，已存在的环境变量优先；缺 key 时明确报错）。**不要在代码里新增硬编码密钥**。
- **LLM 抖动是常态**：单次尝试会碰到 JSON 解析失败或 DeepSeek 瞬时 `402 Insufficient Balance`（余额正常也会偶发），`llm_story.py` 按 `MAX_RETRIES` 重试；仍有约 10% 的集触发「句子覆盖率 <90% → 按场景数均分句子」兜底。排查 402 先用 `.env` 的 key 直连 `/user/balance` 与 `/chat/completions` 复测，别急着判定余额不足。
- **失败集数会自动重跑**：`run_all.py` 只跳过 `success`，`failed` 的条目下次运行会重新执行（`main.py` 同理），不必手动删 `tasks.json` 条目——只有想重跑**已成功**的集才需要手动删。
- **批量跑时看磁盘别看日志**：各阶段是子进程，stdout 是块缓冲，`tee` 出来的日志会滞后几分钟；判断进度看 `work/<id>/scenes/` 的图片数或 `tasks.json` 状态更准。
- **画面常识约束**：`variants.py` 的 `NEGATIVE_BASE` 已加入「现代服饰 / 现代妆容 / 西方面孔 / 现代物品」等负向词，LLM 分镜 prompt 也要求人物为中国古代形象；画面异常时优先检查这两处。
- ComfyUI 未启动时 `comfyui_gen.py` 健康检查失败即 exit(1)，任务记为 `failed`；启动后直接重跑即可（已生成的图会跳过）。
- 出图耗时（本机实测）：4–6 步画风约 20–55s/张，25 步画风（油画/电影感/国风古韵）约 100–150s/张；单集总耗时 138–934s，批量耗时取决于随机画风。
- `bgm/synth_*.mp3` 是合成的兜底垫乐；真实古风素材直接丢进 `bgm/`（mp3/wav/m4a 等）即自动进入随机池。
- `work/` 与 `output/` 已 gitignore，中间产物不进版本库；`stories.json`/`tasks.json`/`bgm/` 入库。
