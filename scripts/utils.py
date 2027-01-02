#!/usr/bin/env python3
"""content-digest 共用工具函数。"""

import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DESKTOP_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
SUBTITLE_PATTERNS = ("*.srt", "*.vtt", "*.ass", "*.json")
AUDIO_PATTERNS = ("*.m4a", "*.mp3", "*.wav", "*.webm", "*.opus", "*.ogg", "*.flac")
VIDEO_PATTERNS = ("*.mp4", "*.mkv", "*.webm", "*.flv", "*.mov", "*.ts", "*.avi")

# ffmpeg 不在 PATH 时，可通过环境变量 CONTENT_DIGEST_FFMPEG_DIR 指定其所在目录
FFMPEG_DIR_ENV = "CONTENT_DIGEST_FFMPEG_DIR"

# 配置文件：默认读取技能目录下的 config.env；可用 CONTENT_DIGEST_CONFIG 指定其它文件
CONFIG_FILE_ENV = "CONTENT_DIGEST_CONFIG"
DEFAULT_CONFIG_FILENAME = "config.env"
SKILL_ROOT = Path(__file__).resolve().parents[1]
_LOADED_CONFIG_FILE = None


def _strip_env_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def read_env_file(path) -> dict:
    """解析 KEY=VALUE 配置文件：忽略空行与 # 注释，去掉成对引号，不展开变量。"""
    data = {}
    try:
        lines = Path(path).read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    except OSError:
        return data
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, raw_value = stripped.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        if not key:
            continue
        data[key] = _strip_env_quotes(raw_value)
    return data


def resolve_config_file(explicit=None, skill_root=None):
    """返回生效的配置文件路径；不存在返回 None。

    优先 explicit / 环境变量 CONTENT_DIGEST_CONFIG；否则用 <技能目录>/config.env。
    """
    candidate = (explicit or os.environ.get(CONFIG_FILE_ENV) or "").strip()
    if candidate:
        path = Path(candidate).expanduser()
        return str(path) if path.is_file() else None
    root = Path(skill_root) if skill_root else SKILL_ROOT
    path = root / DEFAULT_CONFIG_FILENAME
    return str(path) if path.is_file() else None


def load_config_file(explicit=None, skill_root=None):
    """把配置文件键值注入 os.environ（已存在且非空的环境变量优先）。返回 (path, loaded_keys)。"""
    global _LOADED_CONFIG_FILE
    path = resolve_config_file(explicit, skill_root)
    if not path:
        return None, []
    loaded = []
    for key, value in read_env_file(path).items():
        if value == "" or (os.environ.get(key) or "").strip():
            continue
        os.environ[key] = value
        loaded.append(key)
    _LOADED_CONFIG_FILE = path
    return path, loaded


def loaded_config_file():
    """返回本次进程加载到的配置文件路径（未加载返回 None）。"""
    return _LOADED_CONFIG_FILE


def config_info() -> dict:
    return {"config_file": _LOADED_CONFIG_FILE, "config_env": CONFIG_FILE_ENV}


# 先加载配置文件，再让 CONTENT_DIGEST_FFMPEG_DIR 等配置项生效
load_config_file()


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
    """检测平台：bilibili / xiaohongshu / xueqiu / unknown。"""
    url = (url or "").lower()
    if "bilibili.com" in url or "b23.tv" in url:
        return "bilibili"
    if "xiaohongshu.com" in url or "xhslink.com" in url:
        return "xiaohongshu"
    if "xueqiu.com" in url:
        return "xueqiu"
    return "unknown"


def parse_bilibili_note(url: str):
    """识别 B站图文链接（专栏文章 / 图文动态 opus / t.bilibili 动态）。

    返回 dict：{"kind": "article"|"opus", "id": "cv<数字>|opus 数字", "url": "规范页面链接"}；
    不是 B站图文链接时返回 None（视频 / 聚合链接等继续走原有流程）。
    支持形态：
      https://www.bilibili.com/read/cv<数字>
      https://www.bilibili.com/read/mobile?id=<数字>
      https://www.bilibili.com/opus/<数字>（m.bilibili.com 同）
      https://t.bilibili.com/<数字>（旧版动态链接，等价于 opus/<数字>）
    """
    if detect_video_platform(url) != "bilibili":
        return None
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if not (host == "bilibili.com" or host.endswith(".bilibili.com")):
        return None
    segments = [s for s in parsed.path.split("/") if s]
    query = urllib.parse.parse_qs(parsed.query)

    if host == "t.bilibili.com" and len(segments) == 1 and segments[0].isdigit():
        return {"kind": "opus", "id": segments[0],
                "url": "https://www.bilibili.com/opus/" + segments[0]}

    if len(segments) >= 2 and segments[0] == "opus" and segments[1].isdigit():
        return {"kind": "opus", "id": segments[1],
                "url": "https://www.bilibili.com/opus/" + segments[1]}

    if len(segments) >= 2 and segments[0] == "read":
        if segments[1].startswith("cv") and segments[1][2:].isdigit():
            number = segments[1][2:]
            return {"kind": "article", "id": "cv" + number,
                    "url": "https://www.bilibili.com/read/cv" + number}
        if segments[1] == "mobile":
            number = (query.get("id") or [""])[0]
            if number.isdigit():
                return {"kind": "article", "id": "cv" + number,
                        "url": "https://www.bilibili.com/read/cv" + number}
    return None


def parse_xueqiu_note(url: str):
    """识别雪球图文帖链接：xueqiu.com/<用户ID>/<帖子ID>（query 忽略）。

    返回 {"uid", "id", "url"}；其他雪球链接（主页、个股页、行情页等）返回 None。
    """
    if detect_video_platform(url) != "xueqiu":
        return None
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if not (host == "xueqiu.com" or host.endswith(".xueqiu.com")):
        return None
    segments = [s for s in parsed.path.split("/") if s]
    if len(segments) == 2 and segments[0].isdigit() and segments[1].isdigit():
        return {"uid": segments[0], "id": segments[1],
                "url": "https://xueqiu.com/{0}/{1}".format(segments[0], segments[1])}
    return None


def resolve_short_url(url: str, timeout: float = 15) -> str:
    """跟随短链跳转，返回最终 URL；失败时原样返回（不抛异常）。"""
    request = urllib.request.Request(url, headers={"User-Agent": DESKTOP_UA})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.geturl() or url
    except (urllib.error.URLError, OSError, ValueError):
        return url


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
    """从 URL 提取内容 ID（B站视频 / 图文 / 小红书笔记 / 雪球帖子），失败时返回 'video'。"""
    platform = detect_video_platform(url)

    if platform == "bilibili":
        match = re.search(r"/video/(BV[a-zA-Z0-9]+)", url)
        if match:
            return match.group(1)
        match = re.search(r"/video/av(\d+)", url)
        if match:
            return "av" + match.group(1)
        note = parse_bilibili_note(url)
        if note:
            return note["id"] if note["kind"] == "article" else "opus" + note["id"]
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

    elif platform == "xueqiu":
        note = parse_xueqiu_note(url)
        if note:
            return "xq" + note["id"]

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
