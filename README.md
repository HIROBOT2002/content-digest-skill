# video-brief（视频总结技能 · 可移植修改版）

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Agent Skills](https://img.shields.io/badge/format-Agent%20Skills-blue.svg)](https://agentskills.io/specification)

把 YouTube / B站视频转成结构化总结：字幕优先，缺字幕时语音转写，画面承载信息时抽关键帧做视觉分析。

**video-brief**（video + brief）是 `video-summarizer` 的增强可移植修改版，作为独立项目维护：在保留原流程的基础上，去除了对特定 agent、运行环境或私有配置的绑定——不依赖专属路径占位符、不包含硬编码的路径或虚拟环境、不内置镜像地址，只依赖通用的 Python 工具链与 `yt-dlp` / `ffmpeg`。把整个 `video-brief/` 目录放进目标 agent 的技能目录即可使用。

- GitHub 仓库：[`video-brief-skill`](https://github.com/HIROBOT2002/video-brief-skill)（技能名 `video-brief`；仓库名与技能名不同）
- 许可：[MIT](LICENSE)

## 能力

- 平台：YouTube、哔哩哔哩（B站）
- 字幕优先：官方字幕 → 平台自动字幕 → Whisper 转写
- 转写：OpenAI Whisper API，或本地 `faster-whisper` / `openai-whisper`
- 关键帧：按内容节奏双轨抽样（锚点保底 + 场景变化点），带时间戳索引，用于图表、代码、操作步骤等画面分析
- 输出：带时间戳的转录 + Markdown 总结（落到当前工作区 `video-brief-summaries/`）

## 安装

本仓库遵循 [Agent Skills 规范](https://agentskills.io/specification)：仓库根目录就是技能目录，`SKILL.md` 的 `name: video-brief` 与安装目录名一致，`scripts/`、`references/` 使用相对路径引用。仓库名是 `video-brief-skill`，技能名和安装目录名是 `video-brief`，克隆/解压时请把目标目录命名为 `video-brief`：

```bash
# 方式 1：git clone（推荐，便于 git pull --ff-only 更新）
# 注意目标目录写 video-brief，与 SKILL.md 的 name 保持一致
git clone https://github.com/HIROBOT2002/video-brief-skill.git ~/.workbuddy/skills/video-brief

# 若直接 clone 未指定目录，得到的是 video-brief-skill/，移入技能目录并改名为 video-brief 即可：
#   mv video-brief-skill ~/.workbuddy/skills/video-brief

# 其他 agent 的技能目录示例（按目标 agent 的约定替换路径）：
#   Claude Code 用户级：~/.claude/skills/video-brief
#   项目级：            <项目>/.claude/skills/video-brief 或 <项目>/.agents/skills/video-brief

# 方式 2：下载 ZIP 解压到技能目录，确保最终路径为 <技能目录>/video-brief/SKILL.md
```

安装后自查（在任意目录执行绝对路径即可）：

```bash
python ~/.workbuddy/skills/video-brief/scripts/setup_check.py
python ~/.workbuddy/skills/video-brief/tests/smoke_test.py
```

> 新增技能后需重新加载 agent 会话（或重启）才会出现在技能列表中。升级：`git -C ~/.workbuddy/skills/video-brief pull --ff-only`。

## 依赖与安装

- 必需：Python 3.9+、`yt-dlp`
- 推荐：`ffmpeg` / `ffprobe`（抽音频、抽帧、字幕转 srt）
- 可选：`faster-whisper`（本地转写，推荐）或 `openai` + `OPENAI_API_KEY`（API 转写）

```bash
pip install -U yt-dlp

# ffmpeg 用系统包管理器安装，或下载静态包并确保 ffmpeg/ffprobe 在 PATH 中
# （也可通过环境变量 VIDEO_BRIEF_FFMPEG_DIR 指定其所在目录）

pip install faster-whisper   # 可选：本地转写，不依赖系统 ffmpeg
pip install openai           # 可选：Whisper API 转写
```

> 若 `faster-whisper` 报 `open() got an unexpected keyword argument 'metadata_errors'`，
> 是 PyAV 版本过新移除了该参数导致，降级即可：`pip install "av==15.1.0"`。

装完自查：

```bash
python scripts/setup_check.py
```

## 需要目标 Agent / 使用方补充的配置

本项目本身不含任何私有配置；以下项目由目标环境按需提供（全部基于通用环境变量或命令参数，模板见 `config.example.env`）：

| 配置项 | 是否必需 | 说明 |
|---|---|---|
| Python 解释器 | 必需 | 任一可用 Python 3.9+；文档命令以 `python` 为例，只有 `python3` 的环境自行替换 |
| `VIDEO_BRIEF_PYTHON` | 可选 | 默认解释器没装 `faster-whisper` 时，指向装有它的专用 venv 的 python；`run_local.py` 与 `setup_check.py` 都会读取 |
| `VIDEO_BRIEF_FFMPEG_DIR` | 可选 | `ffmpeg`/`ffprobe` 不在 `PATH` 时指定其所在目录 |
| `OPENAI_API_KEY` + `openai` 包 | 仅 API 转写需要 | 不设则只能用本地转写或字幕路线 |
| `HTTPS_PROXY` / `HTTP_PROXY` | 可选 | 所在网络访问 YouTube 等站点受限时由运行环境提供，`yt-dlp` 自动读取 |
| `HF_ENDPOINT` / `HF_HOME` | 可选 | 模型下载的镜像与缓存目录，由使用方按网络情况自行设置（本项目不内置镜像地址）；模型已缓存时自动离线加载 |
| `WHISPER_DISABLE_VAD=1` | 可选 | 强制关闭 VAD（默认开启；VAD 把语音全滤掉，或 onnxruntime 缺失/加载失败时，脚本会自动关闭 VAD 重试） |
| Cookies | 仅 B站登录 / 限制视频需要 | `--cookies-from-browser <browser>` 从浏览器读取，或手动导出 cookies.txt 后用 `--cookies <path>` 传入；属于敏感凭据，不要提交到版本库（`.gitignore` 已忽略 `assets/cookies/`） |
| 工具映射 | 需目标 agent 适配 | SKILL.md 中的"查看关键帧 / 展示文件"用目标 agent 自己的文件读取、多模态读图、文件输出能力完成；读不了图时明确说明"未做画面分析" |
| 工作区写权限 | 需目标环境允许 | 临时文件写 `.video-brief/<视频ID>/`，总结写 `./video-brief-summaries/`（均为相对当前工作目录）；如只允许写特定目录，调用前切换工作目录或让用户指定路径 |
| 技能安装位置 | 由目标环境决定 | 放在任意技能目录即可；SKILL.md 内的脚本与参考文档路径均相对技能目录（`scripts/...`、`references/...`） |
| frontmatter 扩展 | 可选 | 本项目只保留最通用的 `name` / `description` 两个字段；如目标 agent 要求额外元数据（如工具白名单），按其规范自行追加 |

## 用法

在支持 skill 的 agent 里直接说：

```
总结这个视频 https://www.youtube.com/watch?v=xxxxx
帮我归纳这个 B站教程的方法 https://www.bilibili.com/video/BVxxxxx
这个视频讲了什么？[URL]
视频里演示了哪几步操作？[URL]
```

Agent 会按 SKILL.md 的流程执行，不需要手动敲脚本。

## 手动调用（调试用）

```bash
# 1. 只拿字幕
python scripts/download.py --url "URL" --output ".video-brief/BVxxxx"

# 2. 提文本（带时间戳，返回覆盖率）
python scripts/extract_subtitles.py --input-dir ".video-brief/BVxxxx" \
  --output ".video-brief/BVxxxx/transcript.txt" --timestamps

# 3. 字幕不够时补转写（跨平台启动器，自动挑装有 faster-whisper 的解释器并补 --local）
python scripts/download.py --url "URL" --output ".video-brief/BVxxxx" --audio
python scripts/run_local.py --input-dir ".video-brief/BVxxxx" \
  --output ".video-brief/BVxxxx/transcript.txt" --model turbo --timestamps --language zh

# 4. 需要看画面时抽帧（默认 dual：锚点保底 + 场景变化点）
python scripts/download.py --url "URL" --output ".video-brief/BVxxxx/video" --video
python scripts/extract_frames.py --input "<视频文件>" \
  --output-dir ".video-brief/BVxxxx/frames" --max-frames 24
```

## 目录结构

```
video-brief/                        # 仓库 video-brief-skill 根目录 = 技能目录（安装目录名须为 video-brief）
├── SKILL.md                     # 技能定义与工作流（frontmatter name: video-brief）
├── README.md
├── LICENSE                      # MIT
├── config.example.env           # 可选环境变量模板（全部可留空）
├── references/
│   ├── platform_notes.md        # 平台差异、跨平台注意、排障
│   └── prompt_templates.md      # 总结/归纳/问答模板
├── scripts/
│   ├── setup_check.py           # 依赖与能力检查
│   ├── download.py              # 字幕 / 音频 / 视频下载（三模式）
│   ├── extract_subtitles.py     # SRT/VTT/JSON → 文本，报告覆盖率
│   ├── transcribe.py            # Whisper API / 本地转写
│   ├── extract_frames.py        # ffmpeg 抽帧 + frames.json
│   ├── run_local.py             # 跨平台本地转写启动器
│   └── utils.py                 # 共用函数
└── tests/
    └── smoke_test.py            # 安装冒烟测试（仅标准库，离线可跑）
```

## 可移植性说明

核心功能与目录结构保持不变，去除了所有与特定 agent、操作系统或私有环境绑定的内容：

- 名称标识统一为 `video-brief`（video + brief），与原版 `video-summarizer` 明显区分：SKILL.md `name: video-brief`、环境变量前缀（`VIDEO_BRIEF_*`）、默认工作目录（`.video-brief/`、`video-brief-summaries/`）与项目目录名一致；GitHub 仓库名为 `video-brief-skill`，技能目录名与安装目录名须为 `video-brief`。
- 所有文档与脚本只使用相对技能目录的路径（`scripts/...`、`references/...`），不依赖任何特定 agent 的路径占位符。
- 本地转写入口统一为一个跨平台脚本 `scripts/run_local.py`：解释器按 `VIDEO_BRIEF_PYTHON` → 当前解释器 → `PATH` 上的 `python3`/`python` 自动探测，并自动补 `--local`；不含平台专属脚本或固定虚拟环境路径。
- `ffmpeg` / `ffprobe` 的位置只由 `PATH` 或环境变量 `VIDEO_BRIEF_FFMPEG_DIR` 决定，不内置任何系统的默认安装目录。
- `setup_check.py` 只给出通用安装提示（`pip` / 系统包管理器），不内置特定平台的包管理命令；本地转写默认开启 VAD，仅在显式设置 `WHISPER_DISABLE_VAD=1` 时关闭，VAD 依赖缺失或加载失败时自动关闭 VAD 重试（无需按机器做特殊配置）。
- 不内置 HuggingFace 镜像地址，镜像与代理由使用方通过标准环境变量（`HF_ENDPOINT` / `HF_HOME` / `HTTPS_PROXY`）配置；保留"模型已缓存则自动离线加载"。
- 抽帧不新增第三方依赖：状态归并改为纯 Python 计算 MAE，不依赖 numpy。
- 文档只使用通用能力表述（文件读取、视觉查看、文件输出），不绑定具体 agent 或工具名；frontmatter 仅保留通用的 `name` / `description`。

## 来源与许可

- 本项目是 [`video-summarizer`](https://github.com/nothinginterested/video-summarizer-skill)（MIT）的修改版，作为独立项目 `video-brief` 维护。
- 许可：MIT，见 [LICENSE](LICENSE)。
