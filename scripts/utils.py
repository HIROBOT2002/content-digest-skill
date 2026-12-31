#!/usr/bin/env python3
"""content-digest 共用工具函数。"""

import json
import os
import re
import shutil
import sys
import urllib.parse
from pathlib import Path

SUBTITLE_PATTERNS = ("*.srt", "*.vtt", "*.ass", "*.json")
AUDIO_PATTERNS = ("*.m4a", "*.mp3", "*.wav", "*.webm", "*.opus", "*.ogg", "*.flac")
VIDEO_PATTERNS = ("*.mp4", "*.mkv", "*.webm", "*.flv", "*.mov", "*.ts", "*.avi")

# ffmpeg 不在 PATH 时，可通过环境变量 CONTENT_DIGEST_FFMPEG_DIR 指定其所在目录
FFMPEG_DIR_ENV = "CONTENT_DIGEST_FFMPEG_DIR"


def ensure_ffmpeg_on_path() -> bool:
    """ffmpeg 不在 PATH 时，尝试 CONTENT_DIGEST_FFMPEG_DIR 指向的目录并临时注入 PATH。"""
    if shutil.which("ffmpeg"):
        return True
    directory = (os.environ.get(FFMPEG_DIR_ENV) or "").strip()
    if not directory:
        return False
    path = Path(directory)
    if not path.is_dir():
        return False
    if (path / "ffmpeg.exe").exists() or (path / "ffmpeg").exists():
        os.environ["PATH"] = str(path) + os.pathsep + os.environ.get("PATH", "")
        return True
    return False


ensure_ffmpeg_on_path()


def detect_video_platform(url: str) -> str:
    """检测平台：bilibili / xiaohongshu / unknown。"""
    url = (url or "").lower()
    if "bilibili.com" in url or "b23.tv" in url:
        return "bilibili"
    if "xiaohongshu.com" in url or "xhslink.com" in url:
        return "xiaohongshu"
    return "unknown"


def parse_bilibili_container(url: str):
    """识别 B站聚合链接（UP 主空间 / 合集 / 系列 / 合集与系列总览）。

    返回 dict：{"kind", "mid", "id", ...}，不是 B站空间链接（含普通视频链接）时返回 None。
    kind 取值：
      space       UP 主投稿列表：space.bilibili.com/<mid>、/video、/upload/video
      season      合集：space.bilibili.com/<mid>/lists/<season_id>?type=season
                  旧版 /channel/collectiondetail?sid=<season_id>
      series      系列：space.bilibili.com/<mid>/lists/<series_id>?type=series
                  旧版 /channel/seriesdetail?sid=<series_id>
      list        /lists/<id> 但没带 type（或 type 不是 season/series），需按 UP 主列表判断
      lists       合集与系列总览：space.bilibili.com/<mid>/lists
      favlist     收藏夹（暂不支持展开）
      unsupported 空间下的其它子页面（page 字段给出页面名）
    """
    if detect_video_platform(url) != "bilibili":
        return None
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if host != "space.bilibili.com":
        return None
    segments = [s for s in parsed.path.split("/") if s]
    if not segments or not segments[0].isdigit():
        return None
    mid = segments[0]
    rest = segments[1:]
    query = urllib.parse.parse_qs(parsed.query)

    if not rest or rest == ["video"] or rest == ["upload", "video"]:
        return {"kind": "space", "mid": mid, "id": ""}

    if rest == ["lists"]:
        return {"kind": "lists", "mid": mid, "id": ""}

    if len(rest) == 2 and rest[0] == "lists" and rest[1].isdigit():
        list_id = rest[1]
        list_type = (query.get("type") or [""])[0].lower()
        if list_type == "series":
            return {"kind": "series", "mid": mid, "id": list_id}
        if list_type == "season":
            return {"kind": "season", "mid": mid, "id": list_id}
        return {"kind": "list", "mid": mid, "id": list_id}

    if len(rest) == 2 and rest[0] == "channel" and rest[1] in ("collectiondetail", "seriesdetail"):
        sid = (query.get("sid") or [""])[0]
        if sid.isdigit():
            kind = "season" if rest[1] == "collectiondetail" else "series"
            return {"kind": kind, "mid": mid, "id": sid}
        return {"kind": "unsupported", "mid": mid, "id": "", "page": rest[1]}

    if rest[0] == "favlist":
        return {"kind": "favlist", "mid": mid, "id": ""}

    return {"kind": "unsupported", "mid": mid, "id": "", "page": rest[0]}


def extract_video_id(url: str) -> str:
    """从 URL 提取内容 ID（B站视频 ID / 小红书笔记 ID），失败时返回 'video'。"""
    platform = detect_video_platform(url)

    if platform == "bilibili":
        match = re.search(r"/video/(BV[a-zA-Z0-9]+)", url)
        if match:
            return match.group(1)
        match = re.search(r"/video/av(\d+)", url)
        if match:
            return "av" + match.group(1)
        match = re.search(r"b23\.tv/([a-zA-Z0-9]+)", url)
        if match and not match.group(1).startswith("BV"):
            # b23.tv 短码不是 BV 号，加前缀区分，保证不同短链不撞目录
            return "b23-" + match.group(1)
        match = re.search(r"/(BV[a-zA-Z0-9]+)", url)
        if match:
            return match.group(1)

    elif platform == "xiaohongshu":
        # 笔记页链接：/explore/<24位十六进制> 或 /discovery/item/<id>
        match = re.search(r"/(?:explore|discovery/item)/([0-9a-fA-F]{24})", url)
        if match:
            return match.group(1).lower()
        # 短链：xhslink.com/a/xxxx 或 xhslink.com/m/xxxx（短码需联网解析真实 ID）
        match = re.search(r"xhslink\.com/(?:[a-zA-Z]/)?([A-Za-z0-9]+)", url)
        if match:
            return "xhs-" + match.group(1)
        match = re.search(r"/(?:explore|discovery/item)/([0-9a-zA-Z]+)", url)
        if match:
            return match.group(1)

    return "video"


def has_command(name: str) -> bool:
    """命令是否在 PATH 中。"""
    return shutil.which(name) is not None


def has_ffmpeg() -> bool:
    return has_command("ffmpeg")


def has_ffprobe() -> bool:
    return has_command("ffprobe")


def _collect(directory: str, patterns, exclude_suffixes=()) -> list:
    path = Path(directory)
    if not path.is_dir():
        return []
    seen = []
    for pattern in patterns:
        for f in sorted(path.glob(pattern)):
            if not f.is_file():
                continue
            if any(f.name.endswith(suffix) for suffix in exclude_suffixes):
                continue
            seen.append(f)
    # 去重并保持排序
    return sorted(set(seen))


def find_subtitle_files(directory: str) -> list:
    """查找字幕文件，排除 yt-dlp 的元信息 json。"""
    return _collect(directory, SUBTITLE_PATTERNS, exclude_suffixes=(".info.json",))


def find_audio_files(directory: str) -> list:
    return _collect(directory, AUDIO_PATTERNS, exclude_suffixes=(".info.json",))


def find_video_files(directory: str) -> list:
    """查找视频文件。视频目录里可能混有音频，按音轨扩展名排除无意义。"""
    return _collect(directory, VIDEO_PATTERNS, exclude_suffixes=(".info.json",))


def get_video_info(directory: str):
    """读取第一个 *.info.json，没有则返回 None。"""
    files = sorted(Path(directory).glob("*.info.json")) if Path(directory).is_dir() else []
    if not files:
        return None
    try:
        with open(files[0], "r", encoding="utf-8", errors="ignore") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None


def format_duration(seconds) -> str:
    """秒 → H:MM:SS / M:SS。"""
    try:
        total = int(float(seconds or 0))
    except (TypeError, ValueError):
        total = 0
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return "{h}:{m:02d}:{s:02d}".format(h=hours, m=minutes, s=secs)
    return "{m}:{s:02d}".format(m=minutes, s=secs)


def get_video_metadata(directory: str):
    """元数据摘要，供总结时引用。"""
    info = get_video_info(directory)
    if not info:
        return None

    url = info.get("webpage_url") or info.get("original_url") or ""
    duration = info.get("duration")
    return {
        "title": info.get("title") or "未知",
        "duration": format_duration(duration) if duration else "",
        "duration_seconds": duration or 0,
        "uploader": info.get("uploader") or info.get("channel") or "未知",
        "upload_date": info.get("upload_date") or "未知",
        "view_count": info.get("view_count") or 0,
        "platform": detect_video_platform(url),
        "webpage_url": url,
        "description": (info.get("description") or "")[:500],
    }


def emit(payload: dict) -> None:
    """统一的 JSON 输出。"""
    print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def fail(message: str, exit_code: int = 1):
    """输出错误 JSON 并退出。"""
    emit({"success": False, "error": message})
    sys.exit(exit_code)


if __name__ == "__main__":
    for url in (
        "https://www.bilibili.com/video/BV1xx411c7BF",
        "https://b23.tv/BV1xx411c7BF",
        "https://www.xiaohongshu.com/explore/6411cf99000000001300b6d9",
        "http://xhslink.com/a/AbCd1234",
    ):
        print("{0}\n  平台: {1}\n  ID: {2}\n".format(
            url, detect_video_platform(url), extract_video_id(url)))
