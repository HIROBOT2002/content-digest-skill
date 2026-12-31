# content-digest：把视频与图文笔记整理成知识笔记

简体中文 | [English](README_EN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Agent Skills](https://img.shields.io/badge/format-Agent%20Skills-blue.svg)](https://agentskills.io/specification)

把 B站视频和小红书图文笔记整理成**格式统一、篇幅有配额、值得反复阅读**的 Markdown 知识笔记：字幕优先 → 本地 Whisper 转写 → 关键帧 / 图片 → 按 `<UP 主或作者>/<yyyymmdd>-<标题简述>.md` 保存。

`content-digest` 是 [`video-summarizer`](https://github.com/nothinginterested/video-summarizer-skill) 的增强可移植版，作为独立项目维护：不绑定特定 agent、运行环境或私有配置，不内置路径占位符、虚拟环境或镜像地址，只依赖通用 Python 工具链与 `yt-dlp` / `ffmpeg`。把 `content-digest/` 放进目标 agent 的技能目录即可使用。

## 能力

- **平台**：B站视频、小红书图文笔记（视频笔记可先抓正文与封面，再取视频/音频）；其他平台链接直接拒绝
- **B站聚合链接**：UP 主投稿（`space.bilibili.com/<mid>`）、合集、系列与「合集与系列」总览链接先展开为视频列表（含标题、时长、发布时间，可排序/截取）；`batch_prepare.py` 再按视频并发抓字幕 / 音频并给出待转写清单（默认 3 线程，上限 8），最后进入同一写作流程
- **字幕优先**：官方字幕 → 平台自动字幕 → 本地 Whisper 转写
- **转写仅本地**：`faster-whisper`（推荐）或 `openai-whisper`，无在线 API 或 API key；默认开批推理，多视频共享单模型多线程并发（默认自动，最多 3 线程）
- **关键帧**：锚点保底 + 场景变化点双轨抽样，带真实时间戳与覆盖空档，用于图表、代码、操作步骤等画面分析
- **小红书图文**：解析正文、作者、发布时间与标签，按原顺序下载全部图片（纯标准库，无额外依赖）
- **知识笔记**：按 S/M/L/XL 定档配额写作，正文只留结论与展开，来源、素材与定档统一放末尾「附录」；面试题库、课程讲解、知识点汇总等**知识密集型（K 类）**改用「速览 + 知识清单」模板与条目配额（题目 / 答案 / 条件 / 易错分字段，按原文应录尽录，不套全篇字数上限，附录写「收录核对」）

### 笔记模板与定档配额

完整模板与配额规则见 [`references/note_template.md`](references/note_template.md)：上半部分为模板，下半部分为配额规则，两者一起使用，规则不写进笔记。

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

文件名：`yyyymmdd` 取内容发布日期（`upload_date` / 小红书发布时间），缺失时退回整理当天并在附录「来源」注明「整理日」；标题简述去掉话题标签与标点；同一作者同日多条用各自标题区分。

**知识密集型（K 类）**：面试题库、课程讲解、知识点汇总、术语 / 命令速查等以并列题目或知识点为主体的内容，按「用途 / 结构 / 形态」判类（命中任一主条件或形态信号 ≥2 条）；K 类不套用全篇字数上限，改用条目配额：条目数按原文应录尽录（参考区间 K-S ≤5 / K-M ≤15 / K-L ≤35、K-XL 不限），字数约束落在单条（答案 ≤80 字、整条 ≤200 字），附录增设「收录核对」（原文 M 条 / 收录 N 条 / 未收录原因），普通观点 / 访谈 / 播客类规则不变。完整判定与配额见 [`references/note_template.md`](references/note_template.md)。

## 安装

遵循 [Agent Skills 规范](https://agentskills.io/specification)：仓库根目录即技能目录，`SKILL.md` 的 `name: content-digest` 须与安装目录名一致。仓库名为 `content-digest-skill`，安装目录请命名为 `content-digest`：

```bash
# 方式 1：git clone（推荐，便于 git pull --ff-only 更新）
git clone https://github.com/HIROBOT2002/content-digest-skill.git ~/.workbuddy/skills/content-digest

# 未指定目录时得到 content-digest-skill/，重命名后移入技能目录即可：
#   mv content-digest-skill ~/.workbuddy/skills/content-digest

# 其他 agent 的技能目录（按目标约定替换路径）：
#   Claude Code 用户级：~/.claude/skills/content-digest
#   项目级：            <项目>/.claude/skills/content-digest 或 <项目>/.agents/skills/content-digest

# 方式 2：下载 ZIP 解压到技能目录，确保最终路径为 <技能目录>/content-digest/SKILL.md
```

安装后自查（在任意目录执行绝对路径即可）：

```bash
python ~/.workbuddy/skills/content-digest/scripts/setup_check.py
python ~/.workbuddy/skills/content-digest/tests/smoke_test.py
```

> 新增技能后需重新加载 agent 会话（或重启）。升级：`git -C ~/.workbuddy/skills/content-digest pull --ff-only`。

## 依赖

- 必需：Python 3.9+、`yt-dlp`（B站视频与小红书视频笔记；只处理图文笔记时不需要）
- 推荐：`ffmpeg` / `ffprobe`（抽音频、抽帧、字幕转 srt）
- 可选：`faster-whisper`（本地转写，推荐）或 `openai-whisper`（需系统 ffmpeg）
- 可选：`playwright`（仅 `login_check.py --login` 自动导出浏览器登录态用；`pip install playwright`，驱动系统已装 Edge/Chrome，无需 `playwright install`）

```bash
pip install -U yt-dlp
pip install faster-whisper   # 可选：本地转写，不依赖系统 ffmpeg
# ffmpeg / ffprobe 用系统包管理器安装，或下载静态包并加入 PATH
# （也可用 CONTENT_DIGEST_FFMPEG_DIR 指定其所在目录）
```

> 若 `faster-whisper` 报 `open() got an unexpected keyword argument 'metadata_errors'`，是 PyAV 版本过新所致，降级即可：`pip install "av==15.1.0"`。

装完自查：`python scripts/setup_check.py`。

## 环境变量与目标环境

项目不含任何私有配置；以下由目标环境按需提供，均为通用环境变量或命令参数（模板见 `config.example.env`）：

| 配置项 | 要求 | 说明 |
|---|---|---|
| `CONTENT_DIGEST_PYTHON` | 可选 | 默认解释器没装 `faster-whisper` 时，指向装有它的 venv python；`run_local.py` 与 `setup_check.py` 都会读取 |
| `CONTENT_DIGEST_FFMPEG_DIR` | 可选 | `ffmpeg` / `ffprobe` 不在 `PATH` 时指定其所在目录 |
| `HTTPS_PROXY` / `HTTP_PROXY` | 可选 | 所在网络访问 B站 / 小红书受限时由运行环境提供，`yt-dlp` 与脚本均会读取 |
| `HF_ENDPOINT` / `HF_HOME` | 可选 | 模型下载的镜像与缓存目录，由使用方自行设置（项目不内置镜像）；模型已缓存时自动离线加载 |
| `WHISPER_DISABLE_VAD=1` | 可选 | 强制关闭 VAD（默认开启；VAD 滤掉全部语音或 onnxruntime 不可用时自动关闭重试） |
| Cookies（B站 / 小红书） | 仅登录 / 受限内容需要 | B站：`--cookies-from-browser <browser>` 或 `--cookies <path>`（`expand_links.py` 也支持 `--cookie "SESSDATA=..."`；`login_check.py --login` 自动弹出浏览器扫码导出 cookies，或导入扩展导出的 cookies.txt / JSON、校验登录态并实测投稿列表接口）；小红书：`--cookie "a1=...; web_session=..."` 或 `--cookies <cookies.txt>`。属敏感凭据，勿提交（`.gitignore` 已忽略 `assets/cookies/`） |
| 工具映射 | 目标 agent 适配 | 「查看关键帧 / 读取图片 / 展示文件」由目标 agent 的文件读取、多模态读图与文件输出能力完成；读不了图时明确说明 |
| 工作区写权限 | 目标环境允许 | 临时文件写 `.content-digest/<内容ID>/`，笔记写 `./<UP 主或作者>/<yyyymmdd>-<标题简述>.md`（均相对当前工作目录） |

另：解释器为任一可用 Python 3.9+（文档以 `python` 为例，只有 `python3` 的环境自行替换）；技能可放在任意技能目录；frontmatter 仅保留 `name` / `description`，目标 agent 如需额外字段可自行追加。

## 用法

在支持 skill 的 agent 中直接给出链接和需求即可，Agent 会按 `SKILL.md` 的流程执行：

```
帮我归纳这个 B站教程的方法 https://www.bilibili.com/video/BVxxxxx
把这个 UP 主合集里的视频都整理成笔记 https://space.bilibili.com/xxxx/lists/xxxx?type=season
把这篇小红书整理成笔记 https://www.xiaohongshu.com/explore/xxxxxxxx
这个视频讲了什么？[URL]
```

## 手动调用（调试用）

```bash
# 1. 视频：只拿字幕 + 元信息
python scripts/download.py --url "URL" --output ".content-digest/BVxxxx"

# 1b. 展开 B站 UP 主 / 合集 / 系列链接为视频列表（--order asc|desc，--limit N；投稿列表被风控时加 --cookies-from-browser chrome）
python scripts/expand_links.py --url "https://space.bilibili.com/<mid>/lists/<id>?type=season"

# 1c. 批量并发准备：展开 → 并发抓字幕 / 提取文本 / 下载音频 → transcribe_jobs（--workers 默认 3，上限 8；--skip-audio 只给 verdict）
python scripts/batch_prepare.py --url "https://space.bilibili.com/<mid>/lists/<id>?type=season" --limit 5
#     也可接 expand_links.py 的输出：python scripts/batch_prepare.py --links links.json

# 1d. 导入 B站 cookies（Netscape / 扩展 JSON）→ 校验登录态 → 实测投稿列表接口（不带 cookie 参数时默认读 assets/cookies/bilibili.txt；加 --login 自动弹出浏览器扫码导出）
python scripts/login_check.py --cookies "cookies.txt" --test-space 517327498

# 2. 提文本（带时间戳，返回覆盖率）
python scripts/extract_subtitles.py --input-dir ".content-digest/BVxxxx" \
  --output ".content-digest/BVxxxx/transcript.txt" --timestamps

# 3. 字幕不够时补本地转写（自动挑选装有 faster-whisper 的解释器；默认开批推理 --batch-size 8；--beam-size 1 更快）
python scripts/download.py --url "URL" --output ".content-digest/BVxxxx" --audio
python scripts/run_local.py --input-dir ".content-digest/BVxxxx" \
  --output ".content-digest/BVxxxx/transcript.txt" --model turbo --timestamps --language zh

# 3b. 多个视频批量转写：--input-dir/--output 成对重复；共享同一模型并发（--workers 默认 0=自动，GPU 下最多 3 线程）；batch_prepare.py 的 transcribe_jobs[] 直接拼成这些成对参数
python scripts/run_local.py --input-dir ".content-digest/A" --output ".content-digest/A/transcript.txt" \
  --input-dir ".content-digest/B" --output ".content-digest/B/transcript.txt" --workers 0

# 4. 需要看画面时抽帧（默认 dual：锚点保底 + 场景变化点）
python scripts/download.py --url "URL" --output ".content-digest/BVxxxx/video" --video
python scripts/extract_frames.py --input "<视频文件>" \
  --output-dir ".content-digest/BVxxxx/frames" --max-frames 24

# 5. 小红书图文笔记：同一命令（默认抓正文 + 全部图片）
python scripts/download.py --url "https://www.xiaohongshu.com/explore/xxxxxxxx" \
  --output ".content-digest/xxxxxxxx"
# → <id>.info.json + images/01.jpg、02.jpg…

# 6. 算笔记保存路径（<作者>/<yyyymmdd>-<标题>.md，并检查同名冲突）
#    --info-json 用第 1 步输出里的 info_json 路径（B站为 <id>_p1.info.json，小红书为 <id>.info.json）
python scripts/note_path.py --info-json ".content-digest/BVxxxx/BVxxxx_p1.info.json" --base-dir .
```

## 目录结构

```
content-digest/                  # 仓库 content-digest-skill 根目录 = 技能目录（安装目录名须为 content-digest）
├── SKILL.md                     # 技能定义与工作流（name: content-digest）
├── README.md / README_EN.md     # 中文 / 英文说明
├── LICENSE                      # MIT
├── config.example.env           # 可选环境变量模板（全部可留空）
├── references/
│   ├── note_template.md         # 笔记模板 + 定档配额规则（上半模板、下半规则）
│   ├── platform_notes.md        # 平台差异（B站 / 小红书）与排障
│   └── prompt_templates.md      # 各分析类型写法 / 问答 / 输出示例
├── scripts/
│   ├── setup_check.py           # 依赖与能力检查
│   ├── download.py              # 字幕 / 音频 / 视频（yt-dlp）+ 小红书分支
│   ├── xhs_note.py              # 小红书图文抓取：正文、元信息、图片（纯标准库）
│   ├── expand_links.py          # B站 UP 主 / 合集 / 系列链接 → 视频链接列表（纯标准库）
│   ├── batch_prepare.py         # 批量并发准备：抓字幕 / 提取文本 / 下载音频 → transcribe_jobs
│   ├── login_check.py           # B站 cookies 导入 / 登录态校验 / 投稿列表接口实测
│   ├── extract_subtitles.py     # 字幕（SRT/VTT/JSON）→ 带时间戳文本 + 覆盖率
│   ├── transcribe.py            # 本地 Whisper 转写（批推理 + 共享模型多线程并发）
│   ├── run_local.py             # 跨平台本地转写启动器
│   ├── extract_frames.py        # ffmpeg 抽帧 + frames.json
│   ├── note_path.py             # 计算笔记保存路径（含同名冲突检查）
│   └── utils.py                 # 共用函数
└── tests/
    └── smoke_test.py            # 冒烟测试（仅标准库，离线可跑）
```

## 可移植性说明

核心功能与目录结构保持不变，去除所有与特定 agent、操作系统或私有环境绑定的内容：

- **命名统一**：`SKILL.md` 的 `name: content-digest`、环境变量前缀 `CONTENT_DIGEST_*`、默认临时目录 `.content-digest/` 与安装目录名一致（GitHub 仓库名为 `content-digest-skill`）
- **只使用相对路径**：脚本与文档均相对技能目录引用（`scripts/...`、`references/...`），不依赖特定 agent 的路径占位符
- **转写仅本地**：`run_local.py` 依次探测 `CONTENT_DIGEST_PYTHON` → 当前解释器 → `PATH` 上的 `python3`/`python`；无在线转写 API 或 API key
- **依赖最小**：小红书图文抓取与 B站聚合链接展开只用标准库（`urllib` 解析 `__INITIAL_STATE__`、调 B站接口并下载图片）；抽帧 MAE 计算为纯 Python，不依赖 numpy
- **环境自决**：`ffmpeg` 位置、模型镜像与代理只由标准环境变量决定（`CONTENT_DIGEST_FFMPEG_DIR` / `HF_ENDPOINT` / `HF_HOME` / `HTTPS_PROXY`）；`setup_check.py` 只给通用安装提示；文档与 frontmatter 只用通用表述

## 来源与许可

- 修改自 [`video-summarizer`](https://github.com/nothinginterested/video-summarizer-skill)（MIT），作为独立项目 `content-digest` 维护。
- 许可：[MIT](LICENSE)。
