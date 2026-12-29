#!/usr/bin/env python3
"""下载视频字幕 / 音频 / 视频文件（YouTube、B站及 yt-dlp 其他站点）。

三种模式：
  subs  （默认）只取元信息与字幕，不下载媒体
  audio 取音频，供 Whisper 转写
  video 取视频，供抽帧做画面分析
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
)

YOUTUBE_SUB_LANGS = "zh-Hans,zh-Hant,zh.*,en.*,en"
BILIBILI_SUB_LANGS = "all,-danmaku"


def build_command(url, output_dir, mode, sub_langs=None,
                  cookies_file=None, cookies_from_browser=None,
                  max_height=720):
    """拼装 yt-dlp 命令。"""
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
        langs = sub_langs or (
            BILIBILI_SUB_LANGS if platform == "bilibili" else YOUTUBE_SUB_LANGS
        )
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
    Path(output_dir).mkdir(parents=True, exist_ok=True)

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
        description="下载视频字幕/音频/视频（基于 yt-dlp）")
    parser.add_argument("--url", required=True, help="视频 URL")
    parser.add_argument("--output", required=True, help="输出目录")
    parser.add_argument("--mode", choices=["subs", "audio", "video"], default="subs",
                        help="subs=仅字幕（默认） audio=音频 video=视频")
    parser.add_argument("--audio", action="store_true", help="等同于 --mode audio")
    parser.add_argument("--video", action="store_true", help="等同于 --mode video")
    parser.add_argument("--sub-langs", help="覆盖默认字幕语言规则，如 'zh.*,en'")
    parser.add_argument("--cookies", help="cookies.txt 文件路径")
    parser.add_argument("--cookies-from-browser",
                        help="从浏览器读取 cookies：chrome/firefox/edge/brave/safari")
    parser.add_argument("--max-height", type=int, default=720, help="视频最大高度，默认 720")

    args = parser.parse_args()

    mode = args.mode
    if args.video:
        mode = "video"
    elif args.audio:
        mode = "audio"

    result = download(
        url=args.url,
        output_dir=args.output,
        mode=mode,
        sub_langs=args.sub_langs,
        cookies_file=args.cookies,
        cookies_from_browser=args.cookies_from_browser,
        max_height=args.max_height,
    )
    emit(result)
    sys.exit(0 if result.get("success") else 1)


if __name__ == "__main__":
    main()
