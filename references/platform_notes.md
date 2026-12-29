# 平台与排障说明

## B站（bilibili.com）

### 访问限制
- 1080P 及以上清晰度需要登录；总结场景一般 720P 足够（`--max-height 720`）。
- 部分视频有地区限制，连续请求可能触发风控。

### 字幕类型
- **人工字幕**：UP 主或官方添加，质量最高。
- **AI 字幕**：B站自动生成（中文）。
- **弹幕不是字幕**：脚本用 `--sub-langs all,-danmaku` 排除。

### Cookies

方式 1，从浏览器读取（推荐）：

```bash
python scripts/download.py --url "URL" --output "$WORK" --cookies-from-browser chrome
```

支持 chrome、edge、firefox、brave、opera、vivaldi（以 yt-dlp 当前版本为准）。
若浏览器正在运行导致 cookies 数据库被锁定而读取失败，先关闭浏览器再试。

方式 2，手动导出：

1. 浏览器登录 B站，用 "Get cookies.txt" 类扩展导出。
2. 存到任意安全位置（例如 `<技能目录>/assets/cookies/bilibili.txt`，该目录已被 `.gitignore` 忽略），不要把 cookies 提交到版本库。
3. 调用时加 `--cookies "<cookies 文件的绝对路径>"`。

### 常见问题

| 现象 | 处理 |
|---|---|
| `no video formats found` | 换网络出口或隔几分钟再试；必要时加 cookies |
| 拿不到字幕 | 视频本身没字幕，走 `--audio` + `run_local.py` |
| 需要登录 | 加 `--cookies-from-browser chrome` |
| 下载很慢 | B站限流，减少重试频率，或只取字幕 |

---

## YouTube

### 访问要求
- 多数视频无需登录；年龄限制视频需要 cookies。
- 若所在网络访问 YouTube 受限，通过 `HTTPS_PROXY` / `HTTP_PROXY` 环境变量提供代理，`yt-dlp` 会自动读取。

### 字幕类型
- **CC 字幕**：官方或社区贡献，质量最高。
- **自动字幕**：机器生成，专有名词和人名容易错。

### 语言优先级
脚本默认 `zh-Hans,zh-Hant,zh.*,en.*,en`；要强制某语言用 `--sub-langs "en"`。

### 常见问题

| 现象 | 处理 |
|---|---|
| `Video unavailable` | 校验 URL，或视频已删除/私享 |
| 无字幕 | 走 `--audio` + `transcribe.py`（或 `run_local.py`） |
| 下载报错且提示签名问题 | 更新 `yt-dlp`：`pip install -U yt-dlp` |

---

## 跨平台注意

| 问题 | 处理 |
|---|---|
| 解释器命令名不同 | 有的系统只有 `python3`，有的只有 `python`；以能运行 `setup_check.py` 的为准，文档命令中的 `python` 自行替换 |
| 缺 ffmpeg | 用系统包管理器安装，或下载静态包后确保 `ffmpeg` / `ffprobe` 在 `PATH`，或设置 `VIDEO_BRIEF_FFMPEG_DIR`；重开终端后 `ffmpeg -version` 验证 |
| 路径含空格 / 中文 | 脚本内部统一 UTF-8；调用时给路径加引号 |
| 路径过长报错 | 把 `WORK` 放在较浅的目录，如 `<临时目录>/vs/<id>` |
| 安全软件拦截子进程 | 将 ffmpeg 及所用 Python 解释器加入白名单 |

---

## 通用建议

### 字幕质量判断
1. 人工字幕 > B站 AI 字幕 > YouTube 自动字幕。
2. 文件名带 `zh` / `zh-Hans` 的多为人工或平台中文轨。
3. `extract_subtitles.py` 返回的 `coverage` 低于 0.6，或 `char_count` 低于 300，就该补转写。

### 转写选择
| 场景 | 建议 |
|---|---|
| 短视频、追求速度 | Whisper API（`--language zh` 提升中文准确率） |
| 长视频、想省钱 | `--local --model turbo`（或直接用 `run_local.py`） |
| 没有系统 ffmpeg | `pip install faster-whisper`（PyAV 解码，不需要系统 ffmpeg） |
| 首次试用、只想看个大概 | `--model tiny`（75MB，几秒下完） |
| 有 N 卡 | 保持默认 `--device auto`：有可用 CUDA 用 GPU（float16），初始化/推理失败自动回落 CPU；只有强制 `--device cuda` 且缺 CUDA 运行库时才会报错（如 cublas / cudnn 相关库找不到） |

模型首次使用会下载：`tiny`≈75MB、`small`≈480MB、`turbo`≈1.6GB，缓存在 `~/.cache/huggingface`（可用 `HF_HOME` 调整）。
模型已缓存时脚本自动置 `HF_HUB_OFFLINE=1` 离线加载、跳过联网校验；未缓存才联网下载。需要镜像或代理时由使用方设置 `HF_ENDPOINT` / `HF_HUB_OFFLINE` / `HTTPS_PROXY`，本副本不内置任何镜像地址。
本地转写用 `scripts/run_local.py` 启动，会自动挑装有 faster-whisper 的解释器（可用 `VIDEO_BRIEF_PYTHON` 指定具体 python）。

CPU（int8，约 12 核）速度参考：

| 模型 | 速度 | 30 分钟视频约需 |
|---|---|---|
| `small` | 约 2.3× 实时 | 13 分钟 |
| `turbo` | 约 1.3× 实时 | 23 分钟 |
| `tiny` | 快，但中文识别错误明显 | 不建议用于正式总结 |

有 NVIDIA 显卡且装好 CUDA 运行库时，`--device cuda` 可以比 CPU 快数倍。

### 抽帧预算
- 默认策略 `dual`、默认 `--max-frames 24`；该值是上限不是必然产出（格内画面没变化时只留一个锚点）。
- 幻灯片/代码演示：`--scene-threshold 0.20–0.30`（更敏感）；实拍：`0.35–0.45`。
- `--coverage-share` 控制预算里锚点保底的比例（默认 0.5，1.0 等价纯均匀）；`--max-gap` 直接指定期望的最大空档秒数（格子吃满预算、不再分配场景点；预算不足时实际空档会大于设定值）。
- 旧的等间隔采样用 `--strategy uniform --interval 30`；`--interval` 在 `dual` 下被忽略。
- 需要看某一段细节时，可以再跑一次并配合 `--max-width 1600` 提高可读性。

### 清理

```bash
rm -rf "$WORK"   # 先确认 $WORK 确为 .video-brief/ 下的临时目录
```

`./video-brief-summaries/` 下的总结文件是交付物，不要清理。
