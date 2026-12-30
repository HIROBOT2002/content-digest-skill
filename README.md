# content-digest（内容消化为知识笔记 · 可移植技能）

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Agent Skills](https://img.shields.io/badge/format-Agent%20Skills-blue.svg)](https://agentskills.io/specification)

把 B站视频和小红书图文笔记整理成**格式统一、篇幅有配额、值得反复阅读**的知识库笔记：字幕优先 → 本地 Whisper 转写 → 关键帧 / 图片 → 按 `<UP 主或作者>/<yyyymmdd>-<标题简述>.md` 保存。

**content-digest**（content + digest）是 `video-summarizer` 的增强可移植修改版，作为独立项目维护：在保留原流程的基础上，去除了对特定 agent、运行环境或私有配置的绑定——不依赖专属路径占位符、不包含硬编码的路径或虚拟环境、不内置镜像地址，只依赖通用的 Python 工具链与 `yt-dlp` / `ffmpeg`。把整个 `content-digest/` 目录放进目标 agent 的技能目录即可使用。

- GitHub 仓库：[`content-digest-skill`](https://github.com/HIROBOT2002/content-digest-skill)（技能名 `content-digest`；仓库名与技能名不同）
- 许可：[MIT](LICENSE)

## 能力

- **平台**：哔哩哔哩（B站）视频、小红书（图文笔记；视频笔记也可抓正文+封面后取视频/音频）。其他平台的链接会被直接拒绝
- **字幕优先**：官方字幕 → 平台自动字幕 → 本地 Whisper 转写
- **转写仅本地**：`faster-whisper`（推荐）或 `openai-whisper`，不需要任何在线转写 API 或 API key
- **关键帧**：双轨抽样（锚点保底 + 场景变化点），带真实时间戳索引与覆盖空档，用于图表、代码、操作步骤等画面分析
- **小红书图文**：解析笔记页正文、作者、发布时间、标签，按原顺序下载全部图片，逐张读图（纯标准库，无需额外依赖）
- **知识笔记输出**：保存到 `./<UP 主或作者昵称>/<yyyymmdd>-<标题简述>.md`；按 S/M/L/XL 定档配额写作，正文只留结论与展开，来源/素材/定档统一放末尾「附录」

### 笔记模板与定档配额

完整模板与配额规则见 [`references/note_template.md`](references/note_template.md)（上半部分为模板，下半部分为配额规则，一起使用，规则不写进笔记）：

```markdown
# <原标题（去话题标签，不改写）>
> <一句话结论：判断句，≤60 字，带对象或条件>
>
> `#领域/主题` `#类型` ｜ 关联：<>
## 要点
- <3–6 条（按定档），每条 ≤50 字：写事实、判断、数字；不写"作者介绍了…">
## <主题词>
<一段一论点：机制、步骤、边界按需取用；不按时间流水账>
## <主题词>
<…共 1–6 节、每节 ≤200 字，节数与合计见定档>
---
## 附录
- **来源**：<原标题> · <平台> · <UP 主/作者> · <YYYY-MM-DD 发布日> · <URL>
- **素材与存疑**：<官方字幕 / 自动字幕 / Whisper 转写 / 未抽帧 / 关键帧 N 张（最大空档 X 秒）/ 图文图片 N 张（失败 M 张）>；<未覆盖片段、识别不确定处；无则写"无">
- **生成**：content-digest · 定档 <S/M/L/XL>（<视频 N min 或 图文 N 图> · <类型>）· 整理日期 YYYY-MM-DD
```

| 档 | 视频时长 / 图文张数 | 要点 | 主题节（单节 ≤200 字） | 全篇上限* | 读完约 |
|---|---|---|---|---|---|
| S | ≤5 min / 1–3 图 | 3 条 | 1–2 节 · 合计 ≤300 字 | 550 字 | 1.5 分钟 |
| M | 5–20 min / 4–9 图 | 3–4 条 | 2–3 节 · 合计 ≤300→600 字 | 900 字 | 3 分钟 |
| L | 20–60 min / 10–18 图 | 3–5 条 | 3–5 节 · 合计 ≤900 字 | 1250 字 | 4 分钟 |
| XL | >60 min / >18 图 | 4–6 条 | 4–6 节 · 合计 ≤1200 字 | 1600 字 | 5 分钟 |

\* 全篇 = 结论（≤60）+ 要点（每条 ≤50）+ 主题 + 行动（≤40），不含附录。

文件名规则：`yyyymmdd` 取内容发布日期（`upload_date` / 小红书笔记发布时间），缺失时退回整理当天并在附录「来源」注明「整理日」；标题简述去掉话题标签与标点；同一作者同日多条用各自标题区分。

## 安装

本仓库遵循 [Agent Skills 规范](https://agentskills.io/specification)：仓库根目录就是技能目录，`SKILL.md` 的 `name: content-digest` 与安装目录名一致，`scripts/`、`references/` 使用相对路径引用。仓库名是 `content-digest-skill`，技能名和安装目录名是 `content-digest`，克隆/解压时请把目标目录命名为 `content-digest`：

```bash
# 方式 1：git clone（推荐，便于 git pull --ff-only 更新）
# 注意目标目录写 content-digest，与 SKILL.md 的 name 保持一致
git clone https://github.com/HIROBOT2002/content-digest-skill.git ~/.workbuddy/skills/content-digest

# 若直接 clone 未指定目录，得到的是 content-digest-skill/，移入技能目录并改名为 content-digest 即可：
#   mv content-digest-skill ~/.workbuddy/skills/content-digest

# 其他 agent 的技能目录示例（按目标 agent 的约定替换路径）：
#   Claude Code 用户级：~/.claude/skills/content-digest
#   项目级：            <项目>/.claude/skills/content-digest 或 <项目>/.agents/skills/content-digest

# 方式 2：下载 ZIP 解压到技能目录，确保最终路径为 <技能目录>/content-digest/SKILL.md
```

安装后自查（在任意目录执行绝对路径即可）：

```bash
python ~/.workbuddy/skills/content-digest/scripts/setup_check.py
python ~/.workbuddy/skills/content-digest/tests/smoke_test.py
```

> 新增技能后需重新加载 agent 会话（或重启）才会出现在技能列表中。升级：`git -C ~/.workbuddy/skills/content-digest pull --ff-only`。

## 依赖与安装

- 必需：Python 3.9+、`yt-dlp`（B站视频与小红书视频笔记；只处理小红书图文笔记时不需要）
- 推荐：`ffmpeg` / `ffprobe`（抽音频、抽帧、字幕转 srt）
- 可选：`faster-whisper`（本地转写，推荐）或 `openai-whisper`（需系统 ffmpeg）

```bash
pip install -U yt-dlp

# ffmpeg 用系统包管理器安装，或下载静态包并确保 ffmpeg/ffprobe 在 PATH 中
# （也可通过环境变量 CONTENT_DIGEST_FFMPEG_DIR 指定其所在目录）

pip install faster-whisper   # 可选：本地转写，不依赖系统 ffmpeg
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
| `CONTENT_DIGEST_PYTHON` | 可选 | 默认解释器没装 `faster-whisper` 时，指向装有它的专用 venv 的 python；`run_local.py` 与 `setup_check.py` 都会读取 |
| `CONTENT_DIGEST_FFMPEG_DIR` | 可选 | `ffmpeg`/`ffprobe` 不在 `PATH` 时指定其所在目录 |
| `HTTPS_PROXY` / `HTTP_PROXY` | 可选 | 所在网络访问 B站 / 小红书等站点受限时由运行环境提供，`yt-dlp` 与脚本均会读取 |
| `HF_ENDPOINT` / `HF_HOME` | 可选 | 模型下载的镜像与缓存目录，由使用方按网络情况自行设置（本项目不内置镜像地址）；模型已缓存时自动离线加载 |
| `WHISPER_DISABLE_VAD=1` | 可选 | 强制关闭 VAD（默认开启；VAD 把语音全滤掉，或 onnxruntime 缺失/加载失败时，脚本会自动关闭 VAD 重试） |
| Cookies（B站） | 仅 B站登录 / 限制视频需要 | `--cookies-from-browser <browser>` 从浏览器读取，或手动导出 cookies.txt 后用 `--cookies <path>` 传入 |
| Cookies（小红书） | 仅触发登录 / 风控时需要 | `--cookie "a1=...; web_session=..."` 或 `--cookies <Netscape cookies.txt>`；属于敏感凭据，不要提交到版本库（`.gitignore` 已忽略 `assets/cookies/`） |
| 工具映射 | 需目标 agent 适配 | SKILL.md 中的"查看关键帧 / 读取图片 / 展示文件"用目标 agent 自己的文件读取、多模态读图、文件输出能力完成；读不了图时明确说明"未做画面分析 / 未读图" |
| 工作区写权限 | 需目标环境允许 | 临时文件写 `.content-digest/<内容ID>/`，笔记写 `./<UP 主或作者>/<yyyymmdd>-<标题简述>.md`（均为相对当前工作目录）；如只允许写特定目录，调用前切换工作目录或让用户指定路径 |
| 技能安装位置 | 由目标环境决定 | 放在任意技能目录即可；SKILL.md 内的脚本与参考文档路径均相对技能目录（`scripts/...`、`references/...`） |
| frontmatter 扩展 | 可选 | 本项目只保留最通用的 `name` / `description` 两个字段；如目标 agent 要求额外元数据（如工具白名单），按其规范自行追加 |

## 用法

在支持 skill 的 agent 里直接说：

```
帮我归纳这个 B站教程的方法 https://www.bilibili.com/video/BVxxxxx
把这篇小红书整理成笔记 https://www.xiaohongshu.com/explore/xxxxxxxx
这个视频讲了什么？[URL]
```

Agent 会按 SKILL.md 的流程执行，不需要手动敲脚本。

## 手动调用（调试用）

```bash
# 1. 视频：只拿字幕 + 元信息
python scripts/download.py --url "URL" --output ".content-digest/BVxxxx"

# 2. 提文本（带时间戳，返回覆盖率）
python scripts/extract_subtitles.py --input-dir ".content-digest/BVxxxx" \
  --output ".content-digest/BVxxxx/transcript.txt" --timestamps

# 3. 字幕不够时补本地转写（跨平台启动器，自动挑装有 faster-whisper 的解释器）
python scripts/download.py --url "URL" --output ".content-digest/BVxxxx" --audio
python scripts/run_local.py --input-dir ".content-digest/BVxxxx" \
  --output ".content-digest/BVxxxx/transcript.txt" --model turbo --timestamps --language zh

# 4. 需要看画面时抽帧（默认 dual：锚点保底 + 场景变化点）
python scripts/download.py --url "URL" --output ".content-digest/BVxxxx/video" --video
python scripts/extract_frames.py --input "<视频文件>" \
  --output-dir ".content-digest/BVxxxx/frames" --max-frames 24

# 5. 小红书图文笔记：同一命令即可（默认模式抓正文 + 全部图片）
python scripts/download.py --url "https://www.xiaohongshu.com/explore/xxxxxxxx" \
  --output ".content-digest/xxxxxxxx"
# → <id>.info.json + images/01.jpg、02.jpg…

# 6. 算笔记保存路径（<作者>/<yyyymmdd>-<标题>.md，并检查同名冲突）
python scripts/note_path.py --info-json ".content-digest/BVxxxx/BVxxxx.info.json" --base-dir .
```

## 目录结构

```
content-digest/                  # 仓库 content-digest-skill 根目录 = 技能目录（安装目录名须为 content-digest）
├── SKILL.md                     # 技能定义与工作流（frontmatter name: content-digest）
├── README.md
├── LICENSE                      # MIT
├── config.example.env           # 可选环境变量模板（全部可留空）
├── references/
│   ├── note_template.md         # 笔记模板 + 定档配额规则（上半模板、下半规则，一起使用）
│   ├── platform_notes.md        # 平台差异（B站 / 小红书）、跨平台注意、排障
│   └── prompt_templates.md      # 各分析类型写法差异 / 问答 / 输出示例
├── scripts/
│   ├── setup_check.py           # 依赖与能力检查
│   ├── download.py              # 字幕 / 音频 / 视频（yt-dlp）+ 小红书图文笔记分支
│   ├── xhs_note.py              # 小红书图文抓取：正文、元信息、图片下载（纯标准库）
│   ├── extract_subtitles.py     # SRT/VTT/JSON → 文本，报告覆盖率
│   ├── transcribe.py            # 本地 Whisper 转写（faster-whisper / openai-whisper）
│   ├── run_local.py             # 跨平台本地转写启动器
│   ├── extract_frames.py        # ffmpeg 抽帧 + frames.json
│   ├── note_path.py             # 计算笔记保存路径（<作者>/<yyyymmdd>-<标题>.md）
│   └── utils.py                 # 共用函数
└── tests/
    └── smoke_test.py            # 安装冒烟测试（仅标准库，离线可跑）
```

## 可移植性说明

核心功能与目录结构保持不变，去除了所有与特定 agent、操作系统或私有环境绑定的内容：

- 名称标识统一为 `content-digest`：SKILL.md `name: content-digest`、环境变量前缀（`CONTENT_DIGEST_*`）、默认临时目录（`.content-digest/`）与项目目录名一致；GitHub 仓库名为 `content-digest-skill`，技能目录名与安装目录名须为 `content-digest`。
- 所有文档与脚本只使用相对技能目录的路径（`scripts/...`、`references/...`），不依赖任何特定 agent 的路径占位符。
- 转写只使用本地 Whisper 模型（`scripts/run_local.py` 自动探测解释器：`CONTENT_DIGEST_PYTHON` → 当前解释器 → `PATH` 上的 `python3`/`python`）；不包含任何在线转写 API 调用或 API key 配置。
- 小红书图文抓取只用 Python 标准库（`urllib`），解析页面 `__INITIAL_STATE__` 并下载图片；不引入第三方依赖。
- `ffmpeg` / `ffprobe` 的位置只由 `PATH` 或环境变量 `CONTENT_DIGEST_FFMPEG_DIR` 决定，不内置任何系统的默认安装目录。
- `setup_check.py` 只给出通用安装提示（`pip` / 系统包管理器），不内置特定平台的包管理命令；本地转写默认开启 VAD，仅在显式设置 `WHISPER_DISABLE_VAD=1` 时关闭，VAD 依赖缺失或加载失败时自动关闭 VAD 重试。
- 不内置 HuggingFace 镜像地址，镜像与代理由使用方通过标准环境变量（`HF_ENDPOINT` / `HF_HOME` / `HTTPS_PROXY`）配置；保留"模型已缓存则自动离线加载"。
- 抽帧不新增第三方依赖：状态归并改为纯 Python 计算 MAE，不依赖 numpy。
- 文档只使用通用能力表述（文件读取、视觉查看、文件输出），不绑定具体 agent 或工具名；frontmatter 仅保留通用的 `name` / `description`。

## 来源与许可

- 本项目是 [`video-summarizer`](https://github.com/nothinginterested/video-summarizer-skill)（MIT）的修改版，作为独立项目 `content-digest` 维护。
- 许可：MIT，见 [LICENSE](LICENSE)。
