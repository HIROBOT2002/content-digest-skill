---
name: video-brief
description: 下载并总结 YouTube 和 B站（哔哩哔哩）视频。优先抓取官方/自动字幕提取文本，字幕缺失或覆盖不足时用 Whisper 转写音频，画面承载关键信息（课件、演示、代码、图表、操作步骤）时抽取带时间戳的关键帧做视觉分析。当用户给出视频链接、要求总结视频、归纳方法、回答"这个视频讲了什么/里面提到哪些步骤"时使用。
---

# 视频下载与总结

把视频变成可引用的结构化文字：字幕 → 转写 → 关键帧 → 总结。

## 支持平台

- YouTube：`youtube.com`、`youtu.be`
- 哔哩哔哩：`bilibili.com`、`b23.tv`
- 其他 yt-dlp 支持的站点可作为兜底尝试，但 `references/platform_notes.md` 里的调优只覆盖上面两家。

## 环境约定

- 脚本与参考文档都用相对本 SKILL.md 所在目录的路径：`scripts/<name>.py`、`references/<name>.md`。若目标 agent 要求绝对路径，自行拼接技能安装目录。
- 解释器：任何可用的 Python 3.9+。下文命令以 `python` 为例，类 Unix 环境若只有 `python3` 请自行替换。
- 临时工作目录：当前工作目录下的 `.video-brief/<视频ID>/`，不要写到技能目录里。下文用 `WORK` 代指，例如 `WORK=".video-brief/BV1xx411c7BF"`。
- 依赖：`yt-dlp` 必需；`ffmpeg`/`ffprobe` 推荐（抽音频、抽帧、字幕转 srt），缺失时按"降级矩阵"处理，不要卡住整个流程；本地转写可选 `faster-whisper`，API 转写可选 `openai` + `OPENAI_API_KEY`。
- 可选环境变量（全部可留空，模板见 `config.example.env`）：
  - `VIDEO_BRIEF_PYTHON`：装有 `faster-whisper` 的 Python 解释器路径（不设则自动探测）。
  - `VIDEO_BRIEF_FFMPEG_DIR`：`ffmpeg`/`ffprobe` 所在目录（不设则要求已在 `PATH`）。
  - `HF_ENDPOINT` / `HF_HOME`：HuggingFace 镜像与模型缓存目录（网络受限时由使用方自行设置）。
  - `HTTPS_PROXY` / `HTTP_PROXY`：访问 YouTube 等站点所需的代理。
  - `WHISPER_DISABLE_VAD=1`：强制关闭 VAD（默认开启；VAD 把语音全滤掉，或 onnxruntime 缺失/加载失败时，脚本会自动关闭 VAD 重试）。
- 工具映射：文中"查看关键帧""展示文件"等动作，由目标 agent 用自己的文件读取 / 多模态读图 / 文件输出能力完成；读不了图片时直说"未做画面分析"，不要假装看过。

## 工作流程

### 步骤 1：依赖检查

```bash
python scripts/setup_check.py
```

输出末尾是 JSON：`missing_required`（缺了就做不了）、`degraded`（缺了只是少一条能力）。`local_whisper_python` 非空表示已找到装有 `faster-whisper` 的独立解释器，转写直接用步骤 4 的 `run_local.py`，不用再让用户安装。缺项时先告诉用户缺什么、怎么装，再决定是否继续：

- `yt-dlp`：`pip install -U yt-dlp`（或系统包管理器 / 可执行文件）。
- `ffmpeg` / `ffprobe`：用系统包管理器安装，或下载静态包并把可执行文件目录加入 `PATH`（或设置 `VIDEO_BRIEF_FFMPEG_DIR`）。
- 本地转写：`pip install faster-whisper`（推荐）；API 转写：`pip install openai` 并设置 `OPENAI_API_KEY`。

只报当前任务真正需要的缺项。只要走字幕路线，缺 `ffmpeg` 不影响完成总结。

### 步骤 2：抓字幕与元信息（默认不下载媒体）

```bash
WORK=".video-brief/<视频ID>"
python scripts/download.py --url "VIDEO_URL" --output "$WORK"
```

- 这一步只写 `*.info.json` 和字幕文件，几秒完成。
- 输出 JSON 里的 `video_id` 可直接用于目录命名：`WORK=".video-brief/<video_id>"`。
- B站需要登录才给字幕时追加：`--cookies-from-browser chrome`（也支持 edge/firefox/safari 等浏览器，取决于 yt-dlp）。手动导出的 cookies 用 `--cookies <路径>` 传入。
- 平台自动选字幕语言：B站取全部（排除弹幕），YouTube 优先 `zh-Hans/zh-Hant/zh/en`；要换语言用 `--sub-langs`。
- 有 `ffmpeg` 时顺手把字幕转成 `srt`；没有就保留 `vtt`，解析脚本两种都吃。
- 输出 JSON 里 `subtitle_files` 为空（或 `success` 为 false 且错误信息提示无字幕），说明该视频没有可用字幕，直接进步骤 4。

### 步骤 3：提取字幕文本

```bash
python scripts/extract_subtitles.py --input-dir "$WORK" --output "$WORK/transcript.txt" --timestamps
```

始终带 `--timestamps`，总结时才能标时间点。返回的 JSON 里看 `coverage`（字幕末条时间 ÷ 视频时长）和 `char_count` 判断够不够用：

- `char_count` < 约 300 字符
- `coverage` < 0.6（短视频按比例判断，别只盯固定字符数；长视频里字幕只覆盖开头一段是典型信号）
- 时间戳上能看到成段空洞

命中任意一条即视为覆盖不足，走步骤 4。字幕覆盖良好且内容是访谈/播客/单人讲述时，可以跳过抽帧。

### 步骤 4：补语音转写（字幕缺失或覆盖不足时）

```bash
python scripts/download.py --url "VIDEO_URL" --output "$WORK" --audio
```

**本地转写（无需 API key，推荐；默认 `--device auto`，优先 GPU）**：

```bash
python scripts/run_local.py --input-dir "$WORK" --output "$WORK/transcript.txt" --model turbo --timestamps
```

`run_local.py` 会自动挑一个装了 `faster-whisper` 的解释器（`VIDEO_BRIEF_PYTHON` 环境变量 > 当前解释器 > `PATH` 上的 `python3`/`python`），并自动补 `--local`。如果报缺依赖且 `setup_check.py` 的 `local_whisper_python` 为空，才需要提示用户 `pip install faster-whisper`，或用 `VIDEO_BRIEF_PYTHON` 指定已有环境。

**API 模式**（需要 `OPENAI_API_KEY` 和 `openai` 包）：

```bash
python scripts/transcribe.py --input-dir "$WORK" --output "$WORK/transcript.txt" --timestamps
```

- 中文内容加 `--language zh` 提升准确率；长视频用 `--local` 省钱。
- 模型体积与取舍：`tiny`≈75MB（快速预览，中文质量差）、`small`≈480MB（省显存，但 CPU 速度反而慢于 turbo）、`turbo`≈1.6GB（默认，质量最好，GPU float16 约 2–3GB 显存）。赶时间用 `turbo`；显存或内存吃紧才退 `small`。
- 模型已缓存到本地缓存目录（默认 `~/.cache/huggingface`，可用 `HF_HOME` 修改）时自动离线加载、跳过联网校验；未缓存才联网下载。网络受限时由使用方自行设置 `HF_ENDPOINT`（镜像）或代理，脚本不内置任何镜像地址。
- **默认 `--device auto`：有可用 CUDA 就用 GPU（float16），初始化或推理失败会自动回落 CPU**；要强制指定用 `--device cuda` / `--device cpu`。回落后 stderr 会打印一行提示。
- `faster-whisper` 用 PyAV 解码，**不依赖系统 ffmpeg**；只有退回到 `openai-whisper` 时才必须有 ffmpeg。
- API 模式需要 `OPENAI_API_KEY`；两种模式都给不出结果时，明确告诉用户"该视频无法转写"，不要伪造转录内容。

### 步骤 5：判断是否抽帧

满足任一条件就做画面分析：

- 用户问画面、图表、屏幕文字、操作步骤，或点名要关键帧。
- 视频是课件/幻灯片、软件演示、编程教程、图表讲解、游戏流程、绘画或制作过程 —— 画面里常有旁白没说的信息。
- 字幕缺失且音频也拿不到，只能靠画面。

访谈、播客、纯口播且字幕充足时跳过，省时间。

```bash
python scripts/download.py --url "VIDEO_URL" --output "$WORK/video" --video
python scripts/extract_frames.py --input "$WORK/video/<视频文件>" --output-dir "$WORK/frames" --max-frames 50
```

从 `download.py` 的 `video_files` 里取真实视频文件（排除 `.info.json`、字幕、音频）。

**默认是 `--strategy dual` 双轨抽样**：把时间轴切成 K 个格子，每格先放一个保底锚点（保证最坏空档有上界），余下预算按"格内变化最强"分配给场景变化点。这几个参数互相独立：

| 参数 | 管什么 | 怎么调 |
|---|---|---|
| `--coverage-share` | 覆盖：预算里留给保底锚点的比例 | 默认 0.5；想更密就调大，1.0 等价于纯均匀 |
| `--scene-threshold` | 召回：多少分算一次画面变化 | 课件 0.20–0.30，实拍 0.35–0.45；给 9 会退化成纯锚点 |
| `--max-gap` | 期望的最大空档秒数（可选） | 默认 0 按预算与 `--coverage-share` 自动；设定后格子吃满预算、不再分配场景点，预算不足时实际空档会大于设定值 |

`--max-frames` 是帧数上限，不是必然产出数：某个时段画面没变化时，该格就只有一个锚点。

旧行为仍可用 `--strategy uniform --interval 30` 复现（等间隔，不看画面内容）。**注意 `fps` 滤镜的均匀采样与内容无关，同一页停留久会吃满预算、短页可能零帧**，只在需要严格等距时使用。

脚本用 `ffprobe` 定时长、`fps`/`select` 滤镜取帧，并在 `frames.json` 里记录每帧的**实际**时间戳、触发原因（`anchor`/`scene`）与 `scene_score`，另附 `coverage`（整条时间轴的最坏空档：头部、相邻帧、尾部，以及均值）和 `warnings`。容器时长常大于最后一帧时刻，取不到帧时会自动往前退让并记录真实时间。

读 `frames.json`，逐张查看关键帧（用你的文件读取 / 视觉能力），把画面观察对齐到同一时间附近的字幕/转写片段。图表数值、界面文字这类细节不要凭缩略图猜；抽样帧撑不起结论时，明确写出覆盖限制。当前模型读不了图片时，直说"未做画面分析"，不要假装看过。

### 步骤 6：内容分析

结合 `transcript.txt`、关键帧、视频元信息（标题/时长/UP 主/发布日期）按用户诉求输出。要求：

- 明确区分「语音/字幕里说的」和「画面里看到的」，前者可靠度高。
- 重要结论附可回看时间点，格式 `[HH:MM:SS]`。
- 自动字幕和机器转写可能有识别误差，涉及人名、术语、数字时标注不确定。
- 转录超过 5 万字符就先分段摘要，再基于分段摘要作答；需要细节时回到具体时间段。

## 分析类型

1. **视频总结** —— 主题与核心观点、分段内容概述、关键信息与数据、结论要点。
2. **方法归纳** —— 抽出可操作的步骤清单，标注注意事项和前提条件（工具/资源/前置知识）。
3. **问答模式** —— 定位相关段落，给准确回答，必要时引用原话和时间点；视频没讲就直说没讲。

可参考 `references/prompt_templates.md` 里的模板。

## 保存总结

分析完成后把总结写成 Markdown，默认存到**当前工作目录**下的 `video-brief-summaries/`：

- 路径：`./video-brief-summaries/YYYY-MM-DD-视频标题简述.md`（标题里不能做文件名的字符替换成 `-`，控制在 60 字符内）
- 用户指定了位置就用用户的。
- 写完用你的文件输出能力把该文件呈现给用户。

标题/来源信息取自 `*.info.json` 的 `title`、`uploader`、`webpage_url`。

### 模板

```markdown
# 视频标题

> **链接**: [URL](URL)
> **平台**: YouTube / 哔哩哔哩 - [UP 主/频道]
> **时长**: HH:MM:SS
> **总结时间**: YYYY-MM-DD
> **素材**: 官方字幕 / 自动字幕 / Whisper 转写 / 关键帧分析（按实际写）

---

## 核心观点

[一句话概括]

---

## 主要内容

### 一、[主题1] [00:00:00–00:05:30]
- 要点
- 要点

### 二、[主题2] [00:05:30–00:12:10]
- 要点

---

## 关键要点 / 方法清单

- [ ] 要点 1
- [ ] 要点 2

---

## 存疑与覆盖说明

- 时间戳/数值不确定处，或字幕只覆盖部分片段时在此注明（无则不写本节）
```

## 输出文件

`$WORK/` 下可能包含：

| 文件 | 说明 |
|---|---|
| `*.info.json` | 元信息（标题、时长、UP 主、简介） |
| `*.srt` / `*.vtt` | 字幕 |
| `*.m4a` / `*.webm` | 音频（转写用） |
| `transcript.txt` | 最终文本（带时间戳） |
| `video/` | 需要画面分析时下载的视频 |
| `frames/` | 关键帧 + `frames.json` 时间索引 |

## 降级矩阵

| 缺失/失败 | 处理 |
|---|---|
| 没有字幕 | 下音频跑 Whisper；有 `--local` 优先本地 |
| 缺 `ffmpeg` | 字幕照常拿（保留 vtt）；`bestaudio` 仍能下音频，faster-whisper 仍能转写；只有抽帧、srt 转换不可用 |
| 缺 `ffprobe` | 抽帧前算不出时长，脚本会直接报错；改用 `--interval` 固定间隔或提示装 ffmpeg |
| B站要先登录 | 加 `--cookies-from-browser chrome`；仍失败则提示用户导出 cookies 文件并用 `--cookies` 传入 |
| 视频无法下载 | 校验 URL；提示更新 `yt-dlp`（`pip install -U yt-dlp`） |
| GPU 初始化/推理失败 | 自动回落 CPU 重试，无需改参数；仍失败再查 cuDNN/cuBLAS |
| Whisper API 失败 | 改用 `--local`，或检查 `OPENAI_API_KEY` |
| 音频超过 25MB | 脚本自动用 ffmpeg 切片后逐段转写并合并 |

细节排障见 `references/platform_notes.md`。

## 清理

分析完成、总结已保存后删掉临时目录：

```bash
rm -rf "$WORK"   # 先确认 $WORK 确为 .video-brief/ 下的临时目录
```

用户明确说要保留素材（音频、帧、字幕原文件）时不要删。`./video-brief-summaries/` 里的总结文件不属于临时产物，永远不删。

## 示例

- "总结这个视频 https://www.youtube.com/watch?v=xxxxx"
- "帮我归纳这个 B站教程的方法 https://www.bilibili.com/video/BVxxxxx"
- "这个视频讲了什么？[URL]"
- "视频里演示了哪几步操作？[URL]"
