#!/usr/bin/env python3
"""下载视频字幕 / 音频 / 视频（B站，基于 yt-dlp），以及小红书图文笔记。

仅支持 B站与小红书链接；其他链接直接返回「不支持的链接」。
B站 UP 主空间 / 合集 / 系列等聚合链接不是单个视频，会返回错误并提示先用 expand_links.py 展开。

四种模式：
  subs  （默认）只取元信息与字幕，不下载媒体；小红书链接为抓取图文笔记（正文 + 图片）
  note  仅小红书：抓图文笔记（正文 + 图片）
  audio 取音频，供本地 Whisper 转写（小红书仅视频笔记可用）
  video 取视频，供抽帧做画面分析（小红书仅视频笔记可用）
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import (  # noqa: E402
    detect_video_platform,
    emit,
    extract_video_id,
    find_audio_files,
    find_subtitle_files,
    find_video_files,
    has_ffmpeg,
    parse_bilibili_container,
)

BILIBILI_SUB_LANGS = "all,-danmaku"
UNSUPPORTED_URL_ERROR = (
    "不支持的链接：content-digest 仅支持 B站（bilibili.com / b23.tv）"
    "与小红书（xiaohongshu.com / xhslink.com）"
)


def build_command(url, output_dir, mode, sub_langs=None,
                  cookies_file=None, cookies_from_browser=None,
                  max_height=720, cookie=None):
    """拼装 yt-dlp 命令（cookie 仅小红书图文抓取使用，这里忽略）。"""
    platform = detect_video_platform(url)
    ffmpeg = has_ffmpeg()

    cmd = [
        "yt-dlp",
        "--no-playlist",
        "--no-warnings",
        "--write-info-json",
        "-o", os.path.join(output_dir, "%(id)s.%(ext)s"),
    ]

    if mode == "subs":
        langs = sub_langs or BILIBILI_SUB_LANGS
        cmd += [
            "--skip-download",
            "--write-subs",
            "--write-auto-subs",
            "--sub-langs", langs,
        ]
        # 字幕转 srt 需要 ffmpeg；没有就保留 vtt，解析脚本同样支持
        if ffmpeg:
            cmd += ["--convert-subs", "srt"]

    elif mode == "audio":
        if ffmpeg:
            cmd += ["-f", "bestaudio/best", "-x", "--audio-format", "m4a", "--audio-quality", "0"]
        else:
            # 无 ffmpeg 时不能走 -x 后处理，直接取容器本身就是音频的流
            cmd += ["-f", "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best"]

    elif mode == "video":
        if ffmpeg:
            cmd += ["-f", "bv*[height<={h}]+ba/b[height<={h}]/b".format(h=max_height)]
        else:
            # 合并音视频轨也需要 ffmpeg，降级为单文件渐进式流
            cmd += ["-f", "b[height<={h}]/b".format(h=max_height)]

    else:
        raise ValueError("未知模式: " + str(mode))

    if cookies_from_browser:
        cmd += ["--cookies-from-browser", cookies_from_browser]
    elif cookies_file:
        cmd += ["--cookies", cookies_file]

    cmd.append(url)
    return cmd, platform


def _container_error_payload(container, mode):
    """B站聚合链接（UP 主空间 / 合集 / 系列）不是单个视频：拒绝下载并指向 expand_links.py。"""
    kind = container.get("kind")
    if kind == "favlist":
        error = "这是 B站收藏夹链接，暂不支持批量展开"
        hint = "请改用 UP 主投稿 / 合集 / 系列链接，或逐个粘贴视频链接"
    elif kind == "unsupported":
        error = "这是 B站空间页面链接（{0}），不是单个视频".format(container.get("page") or "未知页面")
        hint = ("请改用 UP 主投稿（space.bilibili.com/<mid> 或 /video）、合集、系列，"
                "或逐个粘贴视频链接")
    else:
        label = {
            "space": "UP 主空间链接",
            "season": "合集链接",
            "series": "系列链接",
            "list": "合集/系列链接",
            "lists": "「合集与系列」总览链接",
        }.get(kind, "聚合链接")
        error = "这是 B站的{0}，不是单个视频".format(label)
        hint = ('先用 scripts/expand_links.py 展开全部视频链接（videos[].url），'
                '再逐个运行 download.py：python scripts/expand_links.py --url "<链接>"')
    return {"success": False, "platform": "bilibili", "mode": mode,
            "error": error, "hint": hint}


def _download_xhs(url, output_dir, mode, **kwargs):
    """小红书分支：返回 payload 则直接结束；返回 None 表示继续走 yt-dlp（仅视频笔记的 audio/video）。"""
    import xhs_note

    cookie = kwargs.get("cookie")
    cookies_file = kwargs.get("cookies_file")
    if mode in ("subs", "note"):
        payload = xhs_note.fetch_note(url, output_dir, cookie=cookie, cookies_file=cookies_file)
        if kwargs.get("cookies_from_browser") and payload.get("success") is False:
            payload["hint"] = (payload.get("hint") or "") + \
                "（--cookies-from-browser 仅对 yt-dlp 的视频/音频生效；小红书笔记请用 --cookies 或 --cookie）"
        return payload

    # audio / video：只有视频笔记才有媒体，图文笔记直接给出明确错误
    try:
        note = xhs_note.probe_note(url, cookie=cookie, cookies_file=cookies_file)
    except xhs_note.NoteFetchError as exc:
        return {"success": False, "platform": "xiaohongshu", "mode": mode,
                "error": str(exc), "hint": exc.hint}
    if not note.get("has_video"):
        return {"success": False, "platform": "xiaohongshu", "mode": mode,
                "error": "小红书图文笔记没有音频/视频，无法使用 --audio / --video",
                "hint": "直接去掉 --audio/--video 重跑默认模式，即可抓取正文与图片"}
    return None


def download(url, output_dir, mode="subs", **kwargs):
    output_dir = str(Path(output_dir))
    cookies_file = kwargs.get("cookies_file")
    if cookies_file and not Path(cookies_file).exists():
        return {
            "success": False,
            "error": "cookies 文件不存在: " + str(cookies_file),
            "platform": detect_video_platform(url),
            "mode": mode,
        }
    platform = detect_video_platform(url)
    if platform == "unknown":
        return {"success": False, "platform": platform, "mode": mode,
                "error": UNSUPPORTED_URL_ERROR,
                "hint": "请改用 B站视频或小红书笔记链接"}
    container = parse_bilibili_container(url)
    if container:
        return _container_error_payload(container, mode)
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    if platform == "xiaohongshu":
        result = _download_xhs(url, output_dir, mode, **kwargs)
        if result is not None:
            return result
    elif mode == "note":
        return {"success": False, "platform": platform, "mode": mode,
                "error": "note 模式仅支持小红书链接；B站视频请用 subs/audio/video"}

    cmd, platform = build_command(url, output_dir, mode, **kwargs)
    print("执行: " + " ".join(cmd), file=sys.stderr)

    try:
        result = subprocess.run(cmd, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return {
            "success": False,
            "error": "未找到 yt-dlp。请安装：pip install -U yt-dlp（或用系统包管理器安装）",
            "platform": platform,
            "mode": mode,
        }

    subtitles = [str(f) for f in find_subtitle_files(output_dir)]
    audio = [str(f) for f in find_audio_files(output_dir)]
    videos = [str(f) for f in find_video_files(output_dir)]
    info = [str(f) for f in sorted(Path(output_dir).glob("*.info.json"))]

    success = result.returncode == 0
    payload = {
        "success": success,
        "video_id": extract_video_id(url),
        "platform": platform,
        "mode": mode,
        "output_dir": output_dir,
        "files": [str(f) for f in sorted(Path(output_dir).iterdir()) if f.is_file()],
        "info_json": info[0] if info else None,
        "subtitle_files": subtitles,
        "audio_files": audio,
        "video_files": videos,
        "stderr_tail": (result.stderr or "").strip()[-1500:],
    }

    if not success:
        payload["error"] = "yt-dlp 执行失败，见 stderr_tail"
        return payload

    # 成功的判定按模式落点检查，避免"命令成功但什么都没下到"
    if mode == "subs" and not subtitles:
        payload["success"] = False
        payload["error"] = "该视频没有可用字幕（info.json 已保存），请改用 --audio 转写"
    elif mode == "audio" and not audio:
        payload["success"] = False
        payload["error"] = "音频下载失败或输出为空"
    elif mode == "video" and not videos:
        payload["success"] = False
        payload["error"] = "视频下载失败或输出为空"

    return payload


def main():
    parser = argparse.ArgumentParser(
        description="下载视频字幕/音频/视频（基于 yt-dlp），或抓取小红书图文笔记")
    parser.add_argument("--url", required=True, help="视频 / 笔记 URL")
    parser.add_argument("--output", required=True, help="输出目录")
    parser.add_argument("--mode", choices=["subs", "note", "audio", "video"], default="subs",
                        help="subs=仅字幕（默认；小红书=图文笔记） note=小红书图文笔记 audio=音频 video=视频")
    parser.add_argument("--note", action="store_true", help="等同于 --mode note（仅小红书）")
    parser.add_argument("--audio", action="store_true", help="等同于 --mode audio")
    parser.add_argument("--video", action="store_true", help="等同于 --mode video")
    parser.add_argument("--sub-langs", help="覆盖默认字幕语言规则，如 'zh.*,en'")
    parser.add_argument("--cookies", help="cookies.txt 文件路径（Netscape 格式）")
    parser.add_argument("--cookie", help='直接给 Cookie 头（小红书图文用），如 "a1=xxx; web_session=yyy"')
    parser.add_argument("--cookies-from-browser",
                        help="从浏览器读取 cookies：chrome/firefox/edge/brave/safari（仅 yt-dlp 视频/音频）")
    parser.add_argument("--max-height", type=int, default=720, help="视频最大高度，默认 720")

    args = parser.parse_args()

    mode = args.mode
    if args.video:
        mode = "video"
    elif args.audio:
        mode = "audio"
    elif args.note:
        mode = "note"

    result = download(
        url=args.url,
        output_dir=args.output,
        mode=mode,
        sub_langs=args.sub_langs,
        cookies_file=args.cookies,
        cookie=args.cookie,
        cookies_from_browser=args.cookies_from_browser,
        max_height=args.max_height,
    )
    emit(result)
    sys.exit(0 if result.get("success") else 1)


if __name__ == "__main__":
    main()
