---
name: content-digest
description: 把 B站视频、B站 UP 主投稿/合集/系列链接、小红书图文笔记整理成值得反复阅读的知识库笔记：优先抓官方/自动字幕，字幕缺失或覆盖不足时用本地 Whisper 转写音频（不使用在线 API），画面承载关键信息（课件、演示、代码、图表、操作步骤）时抽取带时间戳的关键帧做视觉分析，小红书图文则逐张读图并提取正文；UP 主空间、合集、系列链接会先自动展开为全部视频链接再逐个走同一流程；结果按 UP 主/作者建文件夹、以「发布日期-标题」命名，按 S/M/L/XL 定档配额写成统一格式的 Markdown 笔记（面试题库、课程讲解、知识点汇总等知识密集型内容另按 K 类「速览 + 知识清单」模板与条目配额保留全部题目、答案与结论）。当用户给出 B站视频或小红书链接、B站 UP 主/合集/系列链接，要求总结、归纳方法、回答"这个视频讲了什么/里面提到哪些步骤"时使用。
---

# 内容消化为知识笔记

把 B站视频 / 小红书图文整理成可反复阅读、格式统一、有篇幅配额的 Markdown 知识笔记：字幕 → 本地转写 → 关键帧/图片 → 笔记（模板 + 附录）。

## 支持平台

| 平台 | 链接形态 | 抓取方式 | 素材 |
|---|---|---|---|
| 哔哩哔哩（B站） | `bilibili.com`、`b23.tv` | yt-dlp | 字幕、音频转写、关键帧 |
| 哔哩哔哩（B站）聚合链接 | UP 主 `space.bilibili.com/<mid>`（`/video`）、合集 `…/lists/<id>?type=season`、系列 `…/lists/<id>?type=series`、旧版 `/channel/collectiondetail?sid=`、`/channel/seriesdetail?sid=`、总览 `…/lists` | 内置 `scripts/expand_links.py`（纯标准库）展开 + `scripts/batch_prepare.py` 并发准备 | 先展开为视频列表，再并发抓取全部视频的字幕 / 音频，最后逐个写笔记 |
| 小红书（图文） | `xiaohongshu.com/explore/<id>`、`/discovery/item/<id>`、`xhslink.com` 短链 | 内置 `scripts/xhs_note.py` | 标题、正文、全部图片 |

- 仅支持 B站视频与小红书笔记；其他平台的链接 `download.py` 会直接返回「不支持的链接」，不要尝试绕过，如实告诉用户当前只支持这两个平台。
- B站聚合链接（UP 主空间 / 合集 / 系列）先用 `expand_links.py` 展开为视频链接（见步骤 2），再用 `batch_prepare.py` 按视频并发抓字幕 / 音频；`download.py` 不直接接受聚合链接，会报错并提示先展开。
- 小红书默认按**图文笔记**抓取（正文 + 图片，见步骤 2）：图片就是全部素材，没有字幕和音频，**跳过步骤 3、4、5**，直接逐张读图并写笔记。
- 小红书**视频笔记**（输出里 `has_video: true`）先按图文抓正文与封面，需要视频/音频时再对同一链接加 `--video` / `--audio` 走 yt-dlp（无字幕，要转写走步骤 4）。

## 环境约定

- 脚本与参考文档都用相对本 SKILL.md 所在目录的路径：`scripts/<name>.py`、`references/<name>.md`。若目标 agent 要求绝对路径，自行拼接技能安装目录。
- 解释器：任何可用的 Python 3.9+。下文命令以 `python` 为例，类 Unix 环境若只有 `python3` 请自行替换。
- 临时工作目录：当前工作目录下的 `.content-digest/<内容ID>/`，不要写到技能目录里。下文用 `WORK` 代指，例如 `WORK=".content-digest/BV1xx411c7BF"`。
- 依赖：`yt-dlp` 必需（B站视频与小红书视频笔记）；`ffmpeg`/`ffprobe` 推荐（抽音频、抽帧、字幕转 srt），缺失时按"降级矩阵"处理，不要卡住整个流程；语音转写**只支持本地** `faster-whisper`（备选 `openai-whisper`），不需要任何 API key。小红书图文笔记抓取、B站聚合链接展开（`expand_links.py`）只用 Python 标准库（`--cookies-from-browser` 会借用 `yt-dlp` 导出浏览器 cookies）；批量准备 `batch_prepare.py` 也只用标准库线程池，内部并发调用 `download.py` / `extract_subtitles.py`。
- 可选环境变量（全部可留空，模板见 `config.example.env`）：
  - `CONTENT_DIGEST_PYTHON`：装有 `faster-whisper` 的 Python 解释器路径（不设则自动探测）。
  - `CONTENT_DIGEST_FFMPEG_DIR`：`ffmpeg`/`ffprobe` 所在目录（不设则要求已在 `PATH`）。
  - `HF_ENDPOINT` / `HF_HOME`：HuggingFace 镜像与模型缓存目录（网络受限时由使用方自行设置）。
  - `HTTPS_PROXY` / `HTTP_PROXY`：访问 B站 / 小红书等站点所需的代理（yt-dlp 与脚本均会读取）。
  - `WHISPER_DISABLE_VAD=1`：强制关闭 VAD（默认开启；VAD 把语音全滤掉，或 onnxruntime 缺失/加载失败时，脚本会自动关闭 VAD 重试）。
- 工具映射：文中"查看关键帧""读取图片""展示文件"等动作，由目标 agent 用自己的文件读取 / 多模态读图 / 文件输出能力完成；读不了图片时直说"未做画面分析 / 未读图"，不要假装看过。

## 工作流程

### 步骤 1：依赖检查

```bash
python scripts/setup_check.py
```

输出末尾是 JSON：`missing_required`（缺了就做不了）、`degraded`（缺了只是少一条能力）、`capabilities`（能力矩阵，含 `xiaohongshu_note`、`bilibili_links`）。`local_whisper_python` 非空表示已找到装有 `faster-whisper` 的独立解释器，转写直接用步骤 4 的 `run_local.py`，不用再让用户安装。缺项时先告诉用户缺什么、怎么装，再决定是否继续：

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

**B站聚合链接（UP 主投稿 / 合集 / 系列）**

用户给的是 UP 主空间、合集、系列或「合集与系列」总览链接（见「支持平台」）时，先展开为视频列表，再用 `batch_prepare.py` 按视频**并发**抓取字幕 / 音频并判定是否需要转写（等价于对 `videos[]` 里每个视频跑步骤 2–3、需要时再跑步骤 4 的音频下载，但并行进行）：

```bash
# 方式 A：展开 + 并发准备一条命令（--order asc|desc，--limit N 只取排序后的前 N 个）
python scripts/batch_prepare.py --url "CONTENT_URL" --workers 3

# 方式 B：先展开保存（可先看列表、让用户确认规模），再并发准备
python scripts/expand_links.py --url "CONTENT_URL" > links.json
python scripts/batch_prepare.py --links links.json --workers 3
```

`expand_links.py` 输出 JSON：

- `source`：`kind`（`space` / `season` / `series` / `lists`）、`mid`、`id`、`name`、`uploader`、`total`；`count` 是本次返回的视频数，`truncated` 表示是否因 `--limit` 截断，`warnings[]` 记录被截断或展开失败的子列表。
- `videos[]`：`index`、`bvid`、`title`、`url`、`duration`、`duration_text`、`pubdate`、`pubdate_text`；总览链接（`/lists`）的每条视频还带 `from`（所属合集/系列）以及顶层 `lists[]` 列表。`videos[].url` 就是后续步骤的 `CONTENT_URL`；`bvid` 可直接用作 `$WORK=".content-digest/<bvid>"`。
- 排序与截取：默认按发布时间从旧到新（`--order asc`）；只要最新几条用 `--order desc --limit N`；`--limit N` 取排序后的前 N 个。
- **规模先确认**：`count` 很大（例如 >10）时先把条数、总时长（`sum(duration)`）和标题列表告诉用户，确认是全部处理还是先用 `--limit` 取一部分，不要不问就开跑几小时的转写。
- **风控**：合集 / 系列 / 总览接口不需要登录；**UP 主投稿列表**接口（`x/space/wbi/arc/search`）容易触发 B站风控（`code -352` / HTTP `412`），常见于机房或代理 IP、短时间多次请求。遇到时**不要连续重试**：加 `--cookies-from-browser chrome`（或 `--cookies <cookies.txt>`、`--cookie "SESSDATA=...; bili_jct=..."`）用登录态重试；仍失败就如实告知，并建议改用该 UP 主的合集 / 系列链接，或逐个粘贴视频链接。登录态是否真的放行，先用 `python scripts/login_check.py --cookies <cookies.txt> --test-space <mid>` 验证（或 `--login` 自动弹出浏览器扫码登录并导出 cookies），一次导入 + nav 校验 + 投稿接口第 1 页实测，不要反复盲试。

`batch_prepare.py` 输出 JSON（每个视频用独立目录 `<work-root>/<bvid>/`，默认 `.content-digest/`）：

- `videos[]`：在展开字段基础上增加 `work_dir`、`uploader`、`upload_date`、`verdict`（`ok` 或 `insufficient: …`）、`char_count`、`coverage`、`needs_transcription`、`transcript`（字幕文本 `<work_dir>/transcript.txt`）、`transcribe_output`（转写输出路径，同为 `transcript.txt`）、`subtitle_files`、`audio_files`、`info_json`、`error`；单个视频失败不影响其它视频，原因写在该条 `error`（音频失败另有 `audio_error`）。
- `transcribe_jobs[]`：需要转写且音频已就绪的 `{bvid, input_dir, output}`；顶层 `ready`（字幕已够用）、`need_transcription`、`audio_ready`、`failed` 是各自条数，`warnings[]` 汇总去重、截断与子列表失败提示。
- **并发边界**：字幕抓取、字幕文本提取、音频抓取按视频在线程池里并发（`--workers` 默认 3，上限 8；只做网络 IO 与本地解析；传 `--cookies` 文件时每个任务用临时副本，避免 yt-dlp 回写互相覆盖）。转写不在这里做：把 `transcribe_jobs[]` 展开成 `--input-dir` / `--output` 成对参数，**一次**调用 `run_local.py` 批量转写（共享一个模型、GPU 上限 3 线程，见步骤 4），例如 `python scripts/run_local.py --input-dir ".content-digest/BV1" --output ".content-digest/BV1/transcript.txt" --input-dir ".content-digest/BV2" --output ".content-digest/BV2/transcript.txt" --model turbo --timestamps`。抽帧（步骤 5）仍是逐视频的 CPU 密集型操作，只对需要画面分析的视频执行。
- **后续步骤**：`verdict=ok` 的直接进步骤 5–6；`transcribe_jobs[]` 里的转写完成后（`transcript.txt` 就绪）进步骤 5–6；`error` 非空的按单个视频流程（步骤 2–4）重试或如实告知。`--skip-audio` 只抓字幕给 verdict、不下载音频（先看哪些视频需要转写时用）；`--cookies-from-browser` / `--cookies` 同时用于下载与（`--url` 时）展开，`--cookie` 只用于展开。最后按步骤 6 逐篇写成 `./<UP 主>/<yyyymmdd>-<标题简述>.md`。

**B站（视频）**

- 这一步只写 `*.info.json` 和字幕文件，几秒完成。
- B站需要登录才给字幕时追加：`--cookies-from-browser chrome`（也支持 edge/firefox/safari 等浏览器，取决于 yt-dlp）。手动导出的 cookies 用 `--cookies <路径>` 传入。
- 平台自动选字幕语言：B站取全部可用轨道（排除弹幕，`--sub-langs all,-danmaku`）；要换语言用 `--sub-langs`。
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

始终带 `--timestamps`，总结时才好核对时间点。返回的 JSON 里看 `coverage`（字幕末条时间 ÷ 视频时长）和 `char_count` 判断够不够用：

- `char_count` < 约 300 字符
- `coverage` < 0.6（短视频按比例判断，别只盯固定字符数；长视频里字幕只覆盖开头一段是典型信号）
- 时间戳上能看到成段空洞

命中任意一条即视为覆盖不足，走步骤 4。字幕覆盖良好且内容是访谈/播客/单人讲述时，可以跳过抽帧（附录「素材与存疑」写「未抽帧」）。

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
- **默认 `--device auto`：有可用 CUDA 就用 GPU（优先 float16，不支持时退 int8 / default），初始化或推理失败会自动回落 CPU**；要强制指定用 `--device cuda` / `--device cpu`。回落后 stderr 会打印一行提示。Windows 下脚本会自动把 pip 安装的 `nvidia/*/bin`（cublas / cudnn / cuda_nvrtc）加入 DLL 搜索路径，避免因缺 `cublas64_12.dll` 误回落 CPU。
- **单条音频默认开批推理**：faster-whisper 用 `BatchedInferencePipeline` 把多个 30 秒窗口打包进 GPU（`--batch-size` 默认 8；传 `1` 关闭，逐段转写），长音频的 GPU 吞吐更高；版本过旧或批推理失败时自动回落逐段模式，无需改参数。另有两个速度旋钮：`--beam-size 1` 用贪心解码（默认 5；解码耗时约省 10%~25%，质量略降）；不传 `--timestamps` 时自动改用无时间戳解码（少生成时间戳 token，约省 5%~15%）。
- **多个视频可批量转写（共享单模型的多线程并发）**：先分别 `download.py --audio` 到各自的 `$WORK`，再把 `--input-dir` / `--output` 成对重复传给 `run_local.py`（聚合链接批量流程直接用 `batch_prepare.py` 输出的 `transcribe_jobs[]`，每项取 `input_dir` / `output` 拼成一对）。所有音频共用同一个已加载模型：不重复加载、显存不翻倍；GPU 推理由 CTranslate2 排队串行，线程只把一条音频的 CPU 预处理（解码 / VAD / 特征提取）与另一条音频的 GPU 推理重叠。默认 `--workers 0` 自动（GPU 下取上限 3；`1`=顺序；`2+`=指定线程数），上限 `min(3, CPU 核数, 音频数)`；CPU 推理、未检测到 CUDA 或初始化回落 CPU 时上限为 1；请求超限会自动限制并在 stderr 说明。实测（RTX 4050 6GB）：3×2 分钟 small 约快 8%，3×6 分钟 small 约快 11%，3×2 分钟 turbo 约快 6%——GPU 推理占大头，线程只能隐藏 CPU 预处理，故收益有限但不会变慢。例：
  `python scripts/run_local.py --input-dir ".content-digest/<id1>" --output ".content-digest/<id1>/transcript.txt" --input-dir ".content-digest/<id2>" --output ".content-digest/<id2>/transcript.txt" --model turbo --timestamps`
- 转写失败或结果为空时，明确告诉用户"该视频无法转写"，不要伪造转录内容。

### 步骤 5：判断是否抽帧（仅视频）

满足任一条件就做画面分析：

- 用户问画面、图表、屏幕文字、操作步骤，或点名要关键帧。
- 视频是课件/幻灯片、软件演示、编程教程、图表讲解、游戏流程、绘画或制作过程 —— 画面里常有旁白没说的信息。
- 字幕缺失且音频也拿不到，只能靠画面。

访谈、播客、纯口播且字幕充足时跳过，省时间，并在附录「素材与存疑」写「未抽帧」。**小红书图文笔记不走这一步**：`images/` 里的每张图片都是素材，要逐张读取，不是抽样。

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

读 `frames.json`，逐张查看关键帧（用你的文件读取 / 视觉能力），把画面观察对齐到同一时间附近的字幕/转写片段。图表数值、界面文字这类细节不要凭缩略图猜；抽样帧撑不起结论时，明确写出覆盖限制（把 `coverage` 的最坏空档写进附录「素材与存疑」，如「关键帧 N 张（最大空档 X 秒）」）。当前模型读不了图片时，直说"未做画面分析"，不要假装看过。

### 步骤 6：定档并写作

结合 `transcript.txt`、关键帧、图片、元信息（标题/时长/UP 主或作者/发布日期/正文），**先定档，再按下方「统一格式」的模板 + 配额规则写作**。要求：

- **定档**：按 `references/note_template.md` 的定档规则，先看素材体量（视频时长 / 图文图片张数）查表，再看类型取低侧或高侧；图文文案 ≥500 字上提一档；时长只定上限、不保底。档位（S/M/L/XL）与配额必须遵守，确需超出按「超额处理」升档，并在附录「生成」里写明。
- **先判类型（普通类 / 知识密集型 K 类）**：面试题库、面经、八股、课程 / 公开课 / 讲义、考点与知识点汇总、术语 / 命令 / 参数速查、对比表等以并列题目或知识点为主体的内容，判为 **知识密集型（K 类）**，用「知识密集型（K 类）模板」+ K 类条目配额（`## 速览` + `## 知识清单`，题目 / 答案 / 条件 / 易错分字段，答案直接写内容不加前缀、不标时间戳，条目按原文应录尽录，不套全篇字数上限，附录写「收录核对」）；其余按普通类。混合内容按密集段占比判断（≥1/3 整篇 K 类）。判定细则见下方「统一格式」。
- 明确区分「语音/字幕里说的」「画面里看到的」「正文/图片里写的」；标题照原文、只去话题标签，不改写。
- 原样引用（确需直引时）：在对应论点后单独一行写 `> 原文 —— [mm:ss]`（图文用 `图 N`），全篇至多 1 处；转写拿不准的字词不引。
- 自动字幕和机器转写可能有识别误差，涉及人名、术语、数字时标注不确定（写入附录「素材与存疑」）。
- 转录超过 5 万字符先分段摘要，再回读关键片段写正文；不要按时间流水账复述。
- 小红书图文：封面/标题常夸张，正文和图片才是内容；图片里的文字（截图、书摘、清单、表格）要读出来并入笔记；正文与图片不一致时指出并注明依据（写入「素材与存疑」）。

## 分析类型

1. **知识笔记（默认）** —— 按「统一格式」的模板与定档规则产出：原标题 → 一句话结论 + 标签行 → 要点 → 主题节 →（可选）行动 → 附录。知识密集型内容（面试题库、课程讲解、知识点汇总等）先判为 K 类，用 K 类模板与条目配额写作，不因字数上限删减题目、答案与知识点。
2. **方法归纳** —— 仍用同一模板与定档；步骤、命令、代码写成列表（一步一行、写到最短可执行，不参与字数封顶、按条另计），注意事项、前提条件、边界写进各主题节。
3. **问答模式** —— 定位相关段落回答；必要引用原话与时间点/图号；内容没讲到就直说没讲到。

模板与配额规则的独立副本在 `references/note_template.md`（与下方「统一格式」一致，含普通模板 + 知识密集型 K 模板，可直接整份交给生成器）；各分析类型的写法差异见 `references/prompt_templates.md`。

## 保存笔记

分析完成后，把笔记写成 Markdown，保存到**当前工作目录**下：

```
./<UP 主或作者昵称>/<yyyymmdd>-<标题简述>.md
```

- **目录名**：`uploader`（B站 UP 主 / 小红书博主昵称）；只保留字母数字（含中文）与连字符，空则 `未知作者`。
- **文件名**：`yyyymmdd-标题简述.md`。`yyyymmdd` 取内容**发布日期**（`*.info.json` 的 `upload_date`）；解析不到时用整理当天，并在附录「来源」的日期后注明「整理日」。标题简述去掉话题标签与标点，最长 30 字。
- 用脚本算路径并检查同名冲突（不会写文件内容）：

```bash
# --info-json 用步骤 2 下载输出里的 info_json 路径（B站为 <id>_p1.info.json，小红书为 <id>.info.json）
python scripts/note_path.py --info-json "$WORK/BV1xx411c7BF_p1.info.json" --base-dir .
```

  输出 JSON 的 `path` 即目标路径，`date_source` 为 `publish` / `digest`。若 `collision: true`（同名文件已存在）：同一篇重跑可直接覆盖；不确定是否为同一篇时先问用户，或用 `alternative_path`（`…-2.md`）。
- 用户指定了位置就用用户的。写完后用你的文件输出能力把该文件呈现给用户。

### 统一格式

正文只保留**值得反复读**的结论与展开；来源、素材、可信度、定档与版本等过程信息一律放末尾「附录」。上半部分为单篇笔记的**模板**，下半部分为配套的**配额规则**：两者一起使用，规则只用于决定篇幅与取舍，不写进笔记。模板分两套：**普通模板**（观点 / 访谈 / 播客 / 叙事类）与**知识密集型（K 类）模板**（面试题库 / 课程讲解 / 知识点汇总等，判定见下方 K 类规则）；先判类型，再选模板与配额。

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

可选行：有可落地的一步时，在 `---` 前加 `## 行动` 和一行 `- <≤40 字>`；没有就按「留空规则」删掉整节，不占位。

**知识密集型（K 类）模板**（面试题库 / 课程讲解 / 知识点汇总 / 术语·命令速查等，判定见下方 K 类规则）

```markdown
# <原标题（去话题标签，不改写）>
> <一句话结论：判断句，≤60 字，带对象或条件>
>
> `#领域/主题` `#知识密集` ｜ 关联：<>
## 速览
- <2–6 条（按 K 档），每条 ≤50 字：全篇总纲与跨题结论，不重复具体答案>
## 知识清单
### <主题 / 章节（照原文分组，不写时间段；只有一个主题就删掉本行）>
1. **<题目 / 术语（照原文，不改写；原文有编号就保留）>**
   - <结论先行，≤80 字；多要点用 ①②③，每点 ≤30 字>
   - 条件 / 易错：<适用条件、边界、反例、易错点；没有就删掉本行>
   - 补充：<例子、推导、依据；没有就删掉本行>
2. **<题目 / 术语>**
   - <…>
---
## 附录
- **来源**：<原标题> · <平台> · <UP 主/作者> · <YYYY-MM-DD 发布日> · <URL>
- **素材与存疑**：<官方字幕 / 自动字幕 / Whisper 转写 / 未抽帧 / 关键帧 N 张（最大空档 X 秒）/ 图文图片 N 张（失败 M 张）>；<未覆盖片段、识别不确定处；无则写"无">
- **收录核对**：原文题目 / 知识点 <M> 条，收录 <N> 条；未收录：<重复问法 / 听不清 / 与主题无关，逐项写出；无则写"无">
- **生成**：content-digest · 定档 K-<S/M/L/XL>（<视频 N min 或 图文 N 图> · 知识密集 · <N> 条）· 整理日期 YYYY-MM-DD
```

可选行同普通模板：需要时在 `---` 前加 `## 行动`（一行 `- <≤40 字>`）；`条件 / 易错`、`补充` 没有就删掉该行，不占位；只有一个主题时删掉 `###` 分组标题。

**定档规则（与模板一起保存，不写进笔记）**

| 档 | 视频时长 / 图文张数 | 要点 | 主题节（单节 ≤200 字） | 全篇上限* | 读完约 |
|---|---|---|---|---|---|
| S | ≤5 min / 1–3 图 | 3 条 | 1–2 节 · 合计 ≤300 字 | 550 字 | 1.5 分钟 |
| M | 5–20 min / 4–9 图 | 3–4 条 | 2–3 节 · 合计 ≤300→600 字 | 900 字 | 3 分钟 |
| L | 20–60 min / 10–18 图 | 3–5 条 | 3–5 节 · 合计 ≤900 字 | 1250 字 | 4 分钟 |
| XL | >60 min / >18 图 | 4–6 条 | 4–6 节 · 合计 ≤1200 字 | 1600 字 | 5 分钟 |

* 全篇 = 结论（≤60）+ 要点（每条 ≤50）+ 主题 + 行动（≤40），不含附录。

- **取档**：先看素材体量并查表，再看类型：观点、访谈、播客取低侧，教程、课程、演示取高侧；时长只定上限、不保底。图文文案 ≥500 字上提一档（小红书单篇 ≤18 图，XL 留给其他平台）。
- **原样引用**：确需直引时，在对应论点后单独一行写 `> 原文 —— [mm:ss]`（图文用 `图 N`），全篇至多 1 处；转写拿不准的字词不引。
- **步骤、命令、代码**：写成列表，一步一行、写到最短可执行；这类不可改写的原文不参与字数封顶，按条另计。
- **超额处理**：先把步骤列表化；仍超就拆（步骤出方法卡、判断入常青笔记，消化稿只留索引和判断）；确需超出则升一档并在“定档”里写明，不许偷偷删边界。
- **减少字数的优先级**：先删铺垫、第二个例子、重复表述；不许删边界条件、反例、数字、失败情况。
- **留空规则**：行动、关联没有就删掉整行；存疑没有写“无”。

**知识密集型（K 类）规则**

| 档 | 视频时长 / 图文张数 | 速览 | 知识条目（参考） | 单条上限 | 读完约 |
|---|---|---|---|---|---|
| K-S | ≤5 min / 1–3 图 | 2–3 条 | ≤5 条 | 答案 ≤80 字；整条 ≤200 字 | 2 分钟 |
| K-M | 5–20 min / 4–9 图 | 3–4 条 | ≤15 条 | 同上 | 5 分钟 |
| K-L | 20–60 min / 10–18 图 | 3–5 条 | ≤35 条 | 同上 | 9 分钟 |
| K-XL | >60 min / >18 图 | 4–6 条 | 不限（按章节分节） | 同上 | 按条目 |

* K 类不用普通表的「全篇字数上限」：正文 = 速览（每条 ≤50 字）+ 知识清单（条件 / 易错 ≤60 字、补充 ≤60 字，整条含题目 ≤200 字）。「参考」条数只用于预估篇幅，不是删条理由。

- **分类（知识密集型 K）**：动笔前先判类，命中任一「主条件」或「形态信号」≥2 条即判 K 类，用 K 模板与条目配额，其余按普通类——
  - 主条件 · 用途 / 标题：面试题、面经、八股、题库、考点、知识点汇总、课程 / 公开课 / 第 N 讲、讲义、教程要点、术语 / 命令 / 参数速查、对比表。
  - 主条件 · 结构：主体是并列、可独立成条的单元（一问一答、一题一解、一术语一解释、一操作一说明），节与节没有前后依赖，打乱顺序仍成立。
  - 形态信号（≥2 条）：成组的定义 / 数字 / 公式 / 步骤 / 对比 / 易错点；原文带题目号或章节号；寒暄、故事、例子占比低，信息密度高（转写中文 ≥ 约 200 字/分钟可作辅助参考）。
  - 不判 K：观点、访谈、播客、故事、测评、体验、新闻评论（主线是论证或叙事，即使夹着金句或一段清单）；单一问题的深度探究。
  - 混合：密集段占全篇 <1/3 → 整篇按普通类，密集段用「知识清单」条目体例；≥1/3 → 整篇按 K 类。图文同样适用（知识卡片 / 书摘清单类，定档仍按图数）。
- **K 类配额**：不套用普通表的全篇字数上限（550–1600 字），改按「条目配额」：① 条目数 = 原文可辨认的独立题目 / 知识点数，应录尽录；表中参考条数超出时不删条目，按主题分节（`###` 分组）、全篇连续编号即可；② 字数约束落在单条：首条直接写答案内容（不加「答案：」前缀）≤80 字（多要点用 ①②③，每点 ≤30 字）、条件 / 易错 ≤60 字、补充 ≤60 字，整条 ≤200 字；③ 速览只写全篇总纲与跨题结论，不重复具体答案。
- **K 类不写时间戳**：正文不展示时间戳——分组标题不加 `(mm:ss–mm:ss)` 时间段、`补充` 不标 `[mm:ss]`、原样引用只写 `> 原文` 不标时间；需要核对出处时回看 transcript.txt。
- **K 类定档写法**：附录「生成」写 `定档 K-<S/M/L/XL>（<视频 N min 或 图文 N 图> · 知识密集 · <N> 条）`；体量定档仍按原表（时长 / 图数），不因条目多升档。
- **K 类超额处理**：先合并同一考点的不同问法为一条（问法变体放题目括号里）；再按主题分节、删第二个例子与补充推导；仍超单条上限才压缩补充文字，或拆成主条 + `追问` 条。**不许删**题目、答案要点、定义、公式、数字、条件、反例 / 易错、步骤。
- **K 类收录核对**：写完对照原文逐段核对：M = 原文可辨认的独立题目 / 知识点数，N = 知识清单条目数；附录「收录核对」逐项写未收录原因（重复问法 / 听不清 / 与主题无关），全部收录写 `无`。M > N 却没写原因视为不合格。
- **K 类减字优先级**：寒暄 / 铺垫 / 重复问法 → 合并同一考点 → 第二个例子 / 补充推导 → 口语化改写；题目、答案、条件、反例、数字、步骤不许删。
- **K 类沿用与留空**：留空规则与附录其余要求同普通类；原样引用全篇至多 1 处（不标时间，见上）；`条件 / 易错`、`补充` 没有就删掉该行；只有一个主题时删掉 `###` 分组标题；`速览` 写不满表中下限说明判错类型，回到普通类。

写作要求：

- 标题照原文标题（去话题标签，不改写）；标签行 `#领域/主题` `#类型` 必写，关联按需，没有就删去 `｜ 关联：…`（保留标签）。
- 一句话结论必须是判断句，带对象或条件，≤60 字；不写"本文介绍了…"式摘要。
- 要点（K 类为速览）每条 ≤50 字，写事实、判断、数字，脱离原文也成立；不写"作者介绍了…""本期视频…"之类元话语。
- 主题节一段一论点，按主题组织，不按时间流水账；节数与合计字数按定档。知识密集型（K 类）不写主题节，改写 `## 知识清单` 逐条展开（题目 / 答案 / 条件·易错 / 补充），同考点不同问法合并为一条（问法放题目括号里），不受普通全篇字数上限约束；答案直接写内容（不加「答案：」前缀），正文不展示时间戳（分组标题不写时间段、补充不标 `[mm:ss]`）。
- 原样引用全篇至多 1 处，必须是原文（字幕/转写/正文/图片文字）的直接引用，不改写后加引号。
- 步骤、命令、代码写成列表，一步一行、写到最短可执行；不计入字数封顶，按条另计。
- 超额按「超额处理」执行（K 类按「K 类超额处理」）；减字按优先级执行（K 类按「K 类减字优先级」），边界条件、反例、数字、失败情况不许删；K 类另不许删题目、答案要点、定义、公式、步骤。
- 附录三行必写：来源、素材与存疑、生成（含定档、体量、类型、整理日期）；日期取整理日时在「来源」日期后注明「整理日」；未抽帧写「未抽帧」，存疑没有写"无"。K 类附录为四行：多一行「收录核对」（原文题目 / 知识点 M 条、收录 N 条、未收录逐项写原因或写"无"），「生成」写 `定档 K-<S/M/L/XL>（<视频 N min 或 图文 N 图> · 知识密集 · <N> 条）`。

## 输出文件

`$WORK/` 下可能包含：

| 文件 | 说明 |
|---|---|
| `*.info.json` | 元信息（标题、时长/发布时间、UP 主/作者、简介、标签等） |
| `*.srt` / `*.vtt` | 字幕（视频） |
| `*.m4a` / `*.webm` | 音频（转写用） |
| `transcript.txt` | 最终文本（带时间戳；批量流程里字幕文本与转写输出同名，转写会覆盖） |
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
| UP 主投稿列表返回 `-352` / HTTP `412` | 触发 B站风控：不要连续重试；加 `--cookies-from-browser chrome`（或 `--cookies` / `--cookie`）用登录态重试；可用 `scripts/login_check.py --cookies <cookies.txt> --test-space <mid>` 一次导入 cookies、校验登录态并实测投稿接口；仍失败如实告知，改用该 UP 主的合集 / 系列链接或逐个粘贴视频链接 |
| 输入的是 UP 主空间 / 合集 / 系列链接 | 先 `expand_links.py` 展开（或直接 `batch_prepare.py --url` 展开并并发准备素材）；`download.py` 遇到聚合链接会报错并提示 |
| 批量准备里个别视频失败 | `batch_prepare.py` 的 `videos[].error` 给出原因，其余视频照常继续；失败项按单个视频流程重试（补 cookies / 换网络），仍失败如实告知 |
| 视频无法下载 | 校验 URL；提示更新 `yt-dlp`（`pip install -U yt-dlp`） |
| 非 B站 / 小红书链接 | `download.py` 返回「不支持的链接」；告诉用户当前只支持 B站与小红书，不要尝试绕过 |
| 小红书页面要登录 / 触发风控 | `--cookie "…"` 或 `--cookies <cookies.txt>` 重试；仍失败如实告知"无法抓取（需要登录）" |
| 小红书图文笔记请求 `--audio`/`--video` | 脚本会报"图文笔记没有音频/视频"；改用默认模式抓正文与图片 |
| 小红书部分图片下载失败 | 输出 JSON 的 `failed_images` / `warnings` 会列出；在附录「素材与存疑」写"N 张中 M 张失败"，并检查是否缺关键信息 |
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

- "帮我归纳这个 B站教程的方法 https://www.bilibili.com/video/BVxxxxx"
- "把这个 UP 主合集里的视频都整理成笔记 https://space.bilibili.com/xxxx/lists/xxxx?type=season"
- "把这篇小红书整理成笔记 https://www.xiaohongshu.com/explore/xxxxxxxx"
- "视频里演示了哪几步操作？[URL]"
