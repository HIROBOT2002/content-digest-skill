---
name: content-digest
description: 把 YouTube、B站视频和小红书图文笔记整理成值得反复阅读的知识库笔记：优先抓官方/自动字幕，字幕缺失或覆盖不足时用本地 Whisper 转写音频（不使用在线 API），画面承载关键信息（课件、演示、代码、图表、操作步骤）时抽取带时间戳的关键帧做视觉分析，小红书图文则逐张读图并提取正文；结果按 UP 主/作者建文件夹、以「发布日期-标题」命名，保存为统一格式的 Markdown 笔记。当用户给出视频或小红书链接、要求总结、归纳方法、回答"这个视频讲了什么/里面提到哪些步骤"时使用。
---

# 内容消化为知识笔记

把视频 / 小红书图文整理成可反复阅读、格式统一的 Markdown 知识笔记：字幕 → 本地转写 → 关键帧/图片 → 笔记（正文 + 附录）。

## 支持平台

| 平台 | 链接形态 | 抓取方式 | 素材 |
|---|---|---|---|
| YouTube | `youtube.com`、`youtu.be` | yt-dlp | 字幕、音频转写、关键帧 |
| 哔哩哔哩 | `bilibili.com`、`b23.tv` | yt-dlp | 字幕、音频转写、关键帧 |
| 小红书（图文） | `xiaohongshu.com/explore/<id>`、`/discovery/item/<id>`、`xhslink.com` 短链 | 内置 `scripts/xhs_note.py` | 标题、正文、全部图片 |
| 其他 | yt-dlp 支持的站点 | yt-dlp 兜底 | 视平台而定 |

- 小红书默认按**图文笔记**抓取（正文 + 图片，见步骤 2）：图片就是全部素材，没有字幕和音频，**跳过步骤 3、4、5**，直接逐张读图并写笔记。
- 小红书**视频笔记**（输出里 `has_video: true`）先按图文抓正文与封面，需要视频/音频时再对同一链接加 `--video` / `--audio` 走 yt-dlp（无字幕，要转写走步骤 4）。

## 环境约定

- 脚本与参考文档都用相对本 SKILL.md 所在目录的路径：`scripts/<name>.py`、`references/<name>.md`。若目标 agent 要求绝对路径，自行拼接技能安装目录。
- 解释器：任何可用的 Python 3.9+。下文命令以 `python` 为例，类 Unix 环境若只有 `python3` 请自行替换。
- 临时工作目录：当前工作目录下的 `.content-digest/<内容ID>/`，不要写到技能目录里。下文用 `WORK` 代指，例如 `WORK=".content-digest/BV1xx411c7BF"`。
- 依赖：`yt-dlp` 必需（YouTube / B站 / 小红书视频）；`ffmpeg`/`ffprobe` 推荐（抽音频、抽帧、字幕转 srt），缺失时按"降级矩阵"处理，不要卡住整个流程；语音转写**只支持本地** `faster-whisper`（备选 `openai-whisper`），不需要任何 API key。小红书图文笔记抓取只用 Python 标准库。
- 可选环境变量（全部可留空，模板见 `config.example.env`）：
  - `CONTENT_DIGEST_PYTHON`：装有 `faster-whisper` 的 Python 解释器路径（不设则自动探测）。
  - `CONTENT_DIGEST_FFMPEG_DIR`：`ffmpeg`/`ffprobe` 所在目录（不设则要求已在 `PATH`）。
  - `HF_ENDPOINT` / `HF_HOME`：HuggingFace 镜像与模型缓存目录（网络受限时由使用方自行设置）。
  - `HTTPS_PROXY` / `HTTP_PROXY`：访问 YouTube / 小红书等站点所需的代理（yt-dlp 与脚本均会读取）。
  - `WHISPER_DISABLE_VAD=1`：强制关闭 VAD（默认开启；VAD 把语音全滤掉，或 onnxruntime 缺失/加载失败时，脚本会自动关闭 VAD 重试）。
- 工具映射：文中"查看关键帧""读取图片""展示文件"等动作，由目标 agent 用自己的文件读取 / 多模态读图 / 文件输出能力完成；读不了图片时直说"未做画面分析 / 未读图"，不要假装看过。

## 工作流程

### 步骤 1：依赖检查

```bash
python scripts/setup_check.py
```

输出末尾是 JSON：`missing_required`（缺了就做不了）、`degraded`（缺了只是少一条能力）、`capabilities`（能力矩阵，含 `xiaohongshu_note`）。`local_whisper_python` 非空表示已找到装有 `faster-whisper` 的独立解释器，转写直接用步骤 4 的 `run_local.py`，不用再让用户安装。缺项时先告诉用户缺什么、怎么装，再决定是否继续：

- `yt-dlp`：`pip install -U yt-dlp`（或系统包管理器 / 可执行文件）。
- `ffmpeg` / `ffprobe`：用系统包管理器安装，或下载静态包并把可执行文件目录加入 `PATH`（或设置 `CONTENT_DIGEST_FFMPEG_DIR`）。
- 本地转写：`pip install faster-whisper`（推荐）；备选 `pip install openai-whisper`（需系统 ffmpeg）。转写只用本地模型，不需要任何 API key。

只报当前任务真正需要的缺项：走字幕路线缺 `ffmpeg` 不影响完成总结；小红书图文笔记只需要 Python（标准库），不依赖 `yt-dlp` / `ffmpeg`。

### 步骤 2：抓取素材与元信息

```bash
WORK=".content-digest/<内容ID>"
python scripts/download.py --url "CONTENT_URL" --output "$WORK"
```

输出 JSON 里的 `video_id`（小红书为 `note_id`，两者都会给）可直接用于目录命名：`WORK=".content-digest/<id>"`。

**YouTube / B站（视频）**

- 这一步只写 `*.info.json` 和字幕文件，几秒完成。
- B站需要登录才给字幕时追加：`--cookies-from-browser chrome`（也支持 edge/firefox/safari 等浏览器，取决于 yt-dlp）。手动导出的 cookies 用 `--cookies <路径>` 传入。
- 平台自动选字幕语言：B站取全部（排除弹幕），YouTube 优先 `zh-Hans/zh-Hant/zh/en`；要换语言用 `--sub-langs`。
- 有 `ffmpeg` 时顺手把字幕转成 `srt`；没有就保留 `vtt`，解析脚本两种都吃。
- 输出 JSON 里 `subtitle_files` 为空（或 `success` 为 false 且错误信息提示无字幕），说明该视频没有可用字幕，直接进步骤 4。

**小红书（图文笔记）**

- 同一命令即可：`download.py` 识别小红书链接后调用 `xhs_note.py`，解析笔记页里的 `__INITIAL_STATE__`，写出 `<笔记ID>.info.json`，并把全部图片按原顺序保存到 `$WORK/images/01.jpg`、`02.jpg`…（`image_files` 给出实际路径）。
- 输出 JSON 关键字段：`note_type`（`image` 图文 / `video` 视频笔记）、`has_video`、`image_count`、`image_files`、`failed_images`、`warnings`。
- 页面要求登录或触发风控（`success: false`，`error` 含 403/461 或"没有 `__INITIAL_STATE__`"）时，用 `--cookies <Netscape cookies.txt>` 或 `--cookie "a1=...; web_session=..."` 重试；仍失败就如实告诉用户"该笔记无法抓取（可能需要登录）"，不要凭标题编造正文。
- 图文笔记**不需要**字幕、转写与抽帧，直接跳到步骤 6（逐张读图 + 写笔记）。`has_video` 为 true 且用户关心视频内容时，再对同一链接执行 `download.py --url ... --output "$WORK/video" --video`（或 `--audio` 后走步骤 4）。

### 步骤 3：提取字幕文本（仅视频）

```bash
python scripts/extract_subtitles.py --input-dir "$WORK" --output "$WORK/transcript.txt" --timestamps
```

始终带 `--timestamps`，总结时才能标时间点。返回的 JSON 里看 `coverage`（字幕末条时间 ÷ 视频时长）和 `char_count` 判断够不够用：

- `char_count` < 约 300 字符
- `coverage` < 0.6（短视频按比例判断，别只盯固定字符数；长视频里字幕只覆盖开头一段是典型信号）
- 时间戳上能看到成段空洞

命中任意一条即视为覆盖不足，走步骤 4。字幕覆盖良好且内容是访谈/播客/单人讲述时，可以跳过抽帧。

### 步骤 4：补语音转写（仅视频；字幕缺失或覆盖不足时）

```bash
python scripts/download.py --url "VIDEO_URL" --output "$WORK" --audio
python scripts/run_local.py --input-dir "$WORK" --output "$WORK/transcript.txt" --model turbo --timestamps
```

- **转写只支持本地模型**：`faster-whisper`（推荐，不依赖系统 ffmpeg）或 `openai-whisper`（需系统 ffmpeg）。不需要任何 API key，也没有在线转写服务选项。
- `run_local.py` 自动挑一个装了 `faster-whisper` 的解释器（`CONTENT_DIGEST_PYTHON` 环境变量 > 当前解释器 > `PATH` 上的 `python3`/`python`）并调用 `transcribe.py`；也可以直接调用 `python scripts/transcribe.py --input-dir "$WORK" --output "$WORK/transcript.txt" --timestamps`（用当前解释器）。
- 如果报缺依赖且 `setup_check.py` 的 `local_whisper_python` 为空，提示用户 `pip install faster-whisper`，或用 `CONTENT_DIGEST_PYTHON` 指定已有环境。
- 中文内容加 `--language zh` 提升准确率。模型体积与取舍：`tiny`≈75MB（快速预览，中文质量差）、`small`≈480MB（省显存，但 CPU 速度反而慢于 turbo）、`turbo`≈1.6GB（默认，质量最好，GPU float16 约 2–3GB 显存）。赶时间用 `turbo`；显存或内存吃紧才退 `small`。
- 模型已缓存到本地缓存目录（默认 `~/.cache/huggingface`，可用 `HF_HOME` 修改）时自动离线加载、跳过联网校验；未缓存才联网下载。网络受限时由使用方自行设置 `HF_ENDPOINT`（镜像）或代理，脚本不内置任何镜像地址。
- **默认 `--device auto`：有可用 CUDA 就用 GPU（float16），初始化或推理失败会自动回落 CPU**；要强制指定用 `--device cuda` / `--device cpu`。回落后 stderr 会打印一行提示。
- 转写失败或结果为空时，明确告诉用户"该视频无法转写"，不要伪造转录内容。

### 步骤 5：判断是否抽帧（仅视频）

满足任一条件就做画面分析：

- 用户问画面、图表、屏幕文字、操作步骤，或点名要关键帧。
- 视频是课件/幻灯片、软件演示、编程教程、图表讲解、游戏流程、绘画或制作过程 —— 画面里常有旁白没说的信息。
- 字幕缺失且音频也拿不到，只能靠画面。

访谈、播客、纯口播且字幕充足时跳过，省时间。**小红书图文笔记不走这一步**：`images/` 里的每张图片都是素材，要逐张读取，不是抽样。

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

读 `frames.json`，逐张查看关键帧（用你的文件读取 / 视觉能力），把画面观察对齐到同一时间附近的字幕/转写片段。图表数值、界面文字这类细节不要凭缩略图猜；抽样帧撑不起结论时，明确写出覆盖限制（把 `coverage` 的最坏空档写进附录）。当前模型读不了图片时，直说"未做画面分析"，不要假装看过。

### 步骤 6：内容分析

结合 `transcript.txt`、关键帧、图片、元信息（标题/时长/UP 主或作者/发布日期/正文）按下方「保存笔记」的统一格式写作。要求：

- 明确区分「语音/字幕里说的」「画面里看到的」「正文/图片里写的」；重要结论附可回看位置：视频用 `[HH:MM:SS]`，图文用 `图 N`。
- 自动字幕和机器转写可能有识别误差，涉及人名、术语、数字时标注不确定。
- 转录超过 5 万字符先分段摘要，再回读关键片段写正文；不要按时间流水账复述。
- 小红书图文：封面/标题常夸张，正文和图片才是内容；图片里的文字（截图、书摘、清单、表格）要读出来并入笔记；正文与图片不一致时指出并注明依据。

## 分析类型

1. **知识笔记（默认）** —— 按「保存笔记」的统一格式产出：一句话结论、要点、主题正文、金句摘录、附录。
2. **方法归纳** —— 仍用统一格式，正文按「步骤 / 注意事项 / 前提条件」组织可执行方法。
3. **问答模式** —— 定位相关段落回答；必要引用原话与时间点/图号；内容没讲到就直说没讲到。

可参考 `references/prompt_templates.md`。

## 保存笔记

分析完成后，把笔记写成 Markdown，保存到**当前工作目录**下：

```
./<UP 主或作者昵称>/<yyyymmdd>-<标题简述>.md
```

- **目录名**：`uploader`（B站 UP 主 / YouTube 频道 / 小红书博主昵称）；只保留字母数字（含中文）与连字符，空则 `未知作者`。
- **文件名**：`yyyymmdd-标题简述.md`。`yyyymmdd` 取内容**发布日期**（`*.info.json` 的 `upload_date`）；解析不到时用整理当天，并在附录注明「日期为整理日」。标题简述去掉话题标签与标点，最长 30 字。
- 用脚本算路径并检查同名冲突（不会写文件内容）：

```bash
python scripts/note_path.py --info-json "$WORK/<id>.info.json" --base-dir .
```

  输出 JSON 的 `path` 即目标路径，`date_source` 为 `publish` / `digest`。若 `collision: true`（同名文件已存在）：同一篇重跑可直接覆盖；不确定是否为同一篇时先问用户，或用 `alternative_path`（`…-2.md`）。
- 用户指定了位置就用用户的。写完后用你的文件输出能力把该文件呈现给用户。

### 统一格式

正文只保留**值得反复读**的结论与展开；来源、素材、可信度、索引、工具与版本等过程信息一律放末尾「附录」。

```markdown
# {{标题}}

> {{一句话结论：这篇内容最值得记住的判断或方法，≤60 字}}

## 要点
- {{3–6 条，每条一句话，脱离原文也成立；直接写事实、判断、数字，不写"作者介绍了…"}}

## 正文

### {{主题 1}}
{{经过消化的内容：机制、依据、方法步骤、边界条件；按主题组织，不按时间顺序流水账}}

### {{主题 2}}
{{…}}

## 金句摘录
> {{原文 1–3 句}} —— [mm:ss] / 图 N

## 行动与启发
- [ ] {{能落地的一步；没有可操作内容时整节删掉}}

---

## 附录
- **来源**：{{标题}} · {{平台}} · {{UP 主/作者}} · {{YYYY-MM-DD}} · <{{URL}}>
- **素材**：{{官方字幕 / 自动字幕 / 本地 Whisper 转写 / 关键帧 N 张（最大空档 X 秒）/ 图文图片 N 张（失败 M 张，若都成功写 N 张）}}
- **覆盖与存疑**：{{未覆盖片段、转写/读图不确定处；无则写"无"}}
- **索引**：{{00:00 主题 / 03:20 主题 / … 或 图 1–图 3 对应内容}}
- **生成**：content-digest · 整理日期 {{YYYY-MM-DD}}{{；日期为整理日时注明}}
```

写作要求：

- 标题照原文标题（可去掉话题标签），不要改写成评论式标题。
- 要点与正文用自己的话写透一个观点，信息密度优先；不写"本期视频""本文""作者认为"之类元话语。
- 金句必须是原文（字幕/转写/正文/图片文字）的直接引用，不改写后加引号；转写不确定的字词不要放进金句。
- 视频按主题归并时间段，时间点放在正文句末或「索引」里；图文按图片序号引用（`图 N`）。
- 全文以 3 分钟内读完为宜；干货少的就短，不凑字数、不写空话。

## 输出文件

`$WORK/` 下可能包含：

| 文件 | 说明 |
|---|---|
| `*.info.json` | 元信息（标题、时长/发布时间、UP 主/作者、简介、标签等） |
| `*.srt` / `*.vtt` | 字幕（视频） |
| `*.m4a` / `*.webm` | 音频（转写用） |
| `transcript.txt` | 最终文本（带时间戳） |
| `video/` | 需要画面分析时下载的视频 |
| `frames/` | 关键帧 + `frames.json` 时间索引 |
| `images/` | 小红书图文笔记的图片（`01.jpg`、`02.jpg`…） |

## 降级矩阵

| 缺失/失败 | 处理 |
|---|---|
| 没有字幕 | 下音频跑本地 Whisper（`run_local.py`）；仍失败如实告知，不伪造 |
| 缺 `ffmpeg` | 字幕照常拿（保留 vtt）；`bestaudio` 仍能下音频，faster-whisper 仍能转写；只有抽帧、srt 转换不可用 |
| 缺 `ffprobe` | 抽帧前算不出时长，脚本会直接报错；改用 `--interval` 固定间隔或提示装 ffmpeg |
| B站要先登录 | 加 `--cookies-from-browser chrome`；仍失败则提示用户导出 cookies 文件并用 `--cookies` 传入 |
| 视频无法下载 | 校验 URL；提示更新 `yt-dlp`（`pip install -U yt-dlp`） |
| 小红书页面要登录 / 触发风控 | `--cookie "…"` 或 `--cookies <cookies.txt>` 重试；仍失败如实告知"无法抓取（需要登录）" |
| 小红书图文笔记请求 `--audio`/`--video` | 脚本会报"图文笔记没有音频/视频"；改用默认模式抓正文与图片 |
| 小红书部分图片下载失败 | 输出 JSON 的 `failed_images` / `warnings` 会列出；在附录「素材」写"N 张中 M 张失败"，并检查是否缺关键信息 |
| 转写报缺依赖 | 提示 `pip install faster-whisper`，或用 `CONTENT_DIGEST_PYTHON` 指定已有环境 |
| GPU 初始化/推理失败 | 自动回落 CPU 重试，无需改参数；仍失败再查 cuDNN/cuBLAS |

细节排障见 `references/platform_notes.md`。

## 清理

分析完成、笔记已保存后删掉临时目录：

```bash
rm -rf "$WORK"   # 先确认 $WORK 确为 .content-digest/ 下的临时目录
```

用户明确说要保留素材（音频、帧、图片、字幕原文件）时不要删。保存到 `<UP 主或作者>/` 下的笔记文件不是临时产物，永远不删。

## 示例

- "总结这个视频 https://www.youtube.com/watch?v=xxxxx"
- "帮我归纳这个 B站教程的方法 https://www.bilibili.com/video/BVxxxxx"
- "把这篇小红书整理成笔记 https://www.xiaohongshu.com/explore/xxxxxxxx"
- "视频里演示了哪几步操作？[URL]"
