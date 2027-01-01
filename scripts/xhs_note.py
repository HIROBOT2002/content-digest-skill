#!/usr/bin/env python3
"""小红书笔记抓取（仅依赖标准库）：图文笔记 + 视频笔记。

做法与 yt-dlp 的小红书提取器一致：读取笔记页 HTML 里的
`window.__INITIAL_STATE__`，取出 `note.noteDetailMap[noteId].note`，
保存标题 / 正文 / 作者 / 发布时间 / 标签等元信息，并下载全部图片（视频笔记为封面 / 画面帧）。

- 支持 `xiaohongshu.com/explore/<id>`、`/discovery/item/<id>` 与 `xhslink.com` 短链（自动跟随跳转）。
- 需要登录/风控时，用 `--cookies <Netscape cookies.txt>` 或 `--cookie "k=v; k2=v2"` 传入。
- 图文笔记：fetch_note 抓正文 + 全部图片，`has_video` 为 false。
- 视频笔记：fetch_note 抓正文 + 封面，`has_video` 为 true、`duration` 为秒数；fetch_media 直接用
  笔记数据里的视频流地址下载（`video` / `audio`），音频用 ffmpeg 抽成 m4a（缺 ffmpeg 时保留 mp4 流并命名 .m4a 供转写）。
"""

import argparse
import datetime
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import emit  # noqa: E402

DESKTOP_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CST = datetime.timezone(datetime.timedelta(hours=8))

_CTYPE_EXT = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
    "image/webp": ".webp", "image/gif": ".gif", "image/avif": ".avif",
    "image/heic": ".heic", "image/heif": ".heif",
}


class NoteFetchError(RuntimeError):
    """抓取/解析失败，带可读的 hint。"""

    def __init__(self, message, hint=""):
        super().__init__(message)
        self.hint = hint


def _http_get(url, headers=None, timeout=30):
    """GET 一个 URL，返回 (bytes, content_type, final_url)。测试里可替换此函数做离线 mock。"""
    request_headers = {
        "User-Agent": DESKTOP_UA,
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
    }
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, headers=request_headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read()
            content_type = response.headers.get("Content-Type", "") if response.headers else ""
            return data, content_type, response.geturl()
    except urllib.error.HTTPError as exc:
        hint = ""
        if exc.code in (401, 403, 461):
            hint = "可能触发登录/风控：导出浏览器 cookies 后用 --cookies <cookies.txt> 或 --cookie \"k=v; ...\" 重试"
        elif exc.code == 404:
            hint = "笔记不存在、已删除或链接失效"
        raise NoteFetchError("HTTP {0}：{1}".format(exc.code, url), hint=hint)
    except urllib.error.URLError as exc:
        raise NoteFetchError(
            "网络请求失败：{0}".format(exc.reason),
            hint="检查网络；访问受限时设置 HTTPS_PROXY / HTTP_PROXY 环境变量")


def cookie_header_from_file(path):
    """从 Netscape 格式 cookies.txt 中挑出小红书相关域名的 cookie，拼成 Cookie 头。"""
    pairs = []
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError as exc:
        raise NoteFetchError("读取 cookies 文件失败：{0}".format(exc))
    for line in lines:
        if not line.strip():
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, name, value = parts[0], parts[5], parts[6]
        if "xiaohongshu.com" in domain or "xhslink.com" in domain:
            pairs.append("{0}={1}".format(name, value))
    return "; ".join(pairs)


def _replace_undefined(text):
    """把 JS 对象里的 undefined 字面量换成 null（字符串内部不替换）。"""
    out, i, n = [], 0, len(text)
    in_string, quote, escaped = False, "", False
    token = "undefined"
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                in_string = False
            i += 1
            continue
        if ch in ("'", '"'):
            in_string, quote = True, ch
            out.append(ch)
            i += 1
            continue
        if text.startswith(token, i):
            before = text[i - 1] if i > 0 else " "
            after = text[i + len(token)] if i + len(token) < n else " "
            if not (before.isalnum() or before in "_$") and not (after.isalnum() or after in "_$"):
                out.append("null")
                i += len(token)
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def extract_initial_state(html):
    """从页面 HTML 里取出 window.__INITIAL_STATE__ 对象。"""
    match = re.search(r"window\.__INITIAL_STATE__\s*=\s*", html)
    if not match:
        raise NoteFetchError(
            "页面中没有 __INITIAL_STATE__，可能触发了登录/风控，或小红书页面结构已变化",
            hint="先确认链接可在浏览器打开；需要登录时用 --cookies 传入 cookies.txt")
    start = html.find("{", match.end())
    if start < 0:
        raise NoteFetchError("页面数据格式异常：__INITIAL_STATE__ 后没有对象")
    end = html.find("</script>", start)
    chunk = html[start:end if end != -1 else len(html)].strip().rstrip(";").strip()
    candidate = chunk
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        candidate = _replace_undefined(chunk)
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            try:
                obj, _ = json.JSONDecoder().raw_decode(candidate)
                return obj
            except json.JSONDecodeError as exc:
                raise NoteFetchError("解析页面 __INITIAL_STATE__ 失败：" + str(exc))


def _pick_note(state, note_id=""):
    """在 noteDetailMap 中定位笔记对象，返回 (note_key, note)。"""
    note_section = state.get("note") if isinstance(state, dict) else None
    detail_map = (note_section or {}).get("noteDetailMap") if isinstance(note_section, dict) else None
    if not isinstance(detail_map, dict):
        return "", None

    ordered = []
    if note_id and note_id in detail_map:
        ordered.append((note_id, detail_map[note_id]))
    for key, value in detail_map.items():
        if key != note_id:
            ordered.append((key, value))
    for key, entry in ordered:
        if not isinstance(entry, dict):
            continue
        note = entry.get("note") if isinstance(entry.get("note"), dict) else entry
        if isinstance(note, dict) and (note.get("imageList") or note.get("video") or note.get("title")):
            return key, note
    return "", None


def _best_image_url(image):
    """从 imageList 的单张图片里按可靠性挑一个可下载 URL。"""
    if not isinstance(image, dict):
        return ""
    info_list = image.get("infoList")
    if isinstance(info_list, list):
        preferred = ["WB_DFT", "WB_PRV"]
        for scene in preferred:
            for item in info_list:
                if isinstance(item, dict) and item.get("imageScene") == scene and item.get("url"):
                    return item["url"]
        for item in info_list:
            if isinstance(item, dict) and item.get("url"):
                return item["url"]
    for key in ("urlDefault", "url", "urlPre"):
        if image.get(key):
            return image[key]
    return ""


def _normalize_images(image_list):
    images = []
    seen = set()
    for item in image_list or []:
        url = _best_image_url(item)
        if not url or url in seen:
            continue
        seen.add(url)
        images.append({
            "url": url,
            "width": item.get("width") if isinstance(item, dict) else None,
            "height": item.get("height") if isinstance(item, dict) else None,
        })
    return images


def _parse_time(value):
    """毫秒时间戳 → (yyyymmdd, 'YYYY-MM-DD HH:MM')；解析失败返回 ('', '')。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "", ""
    if number <= 0:
        return "", ""
    if number > 1e12:  # 毫秒
        number /= 1000.0
    try:
        moment = datetime.datetime.fromtimestamp(number, CST)
    except (OverflowError, OSError, ValueError):
        return "", ""
    return moment.strftime("%Y%m%d"), moment.strftime("%Y-%m-%d %H:%M")


def _parse_video(note):
    """解析视频笔记的 video 字段：返回 {has_video, duration, formats, origin_url}。"""
    video = note.get("video") if isinstance(note.get("video"), dict) else {}
    media = video.get("media") if isinstance(video.get("media"), dict) else {}
    streams = media.get("stream") if isinstance(media.get("stream"), dict) else {}
    formats = []
    for codec_key, items in streams.items():
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            master = item.get("masterUrl") or ""
            backups = [u for u in (item.get("backupUrls") or []) if isinstance(u, str) and u]
            urls = []
            for url in [master] + backups:
                if url and url not in urls:
                    urls.append(url)
            if not urls:
                continue
            formats.append({
                "codec": str(codec_key).lower(),
                "urls": urls,
                "width": item.get("width"),
                "height": item.get("height"),
                "fps": item.get("fps"),
                "video_bitrate": item.get("videoBitrate"),
                "audio_bitrate": item.get("audioBitrate"),
                "size": item.get("size"),
                "duration_ms": item.get("duration"),
                "video_codec": item.get("videoCodec"),
                "audio_codec": item.get("audioCodec"),
                "quality_type": item.get("qualityType"),
                "format": item.get("format"),
            })

    duration = None
    for fmt in formats:
        try:
            value = float(fmt.get("duration_ms"))
        except (TypeError, ValueError):
            continue
        if value > 0:
            duration = value / 1000.0
            break
    if duration is None:
        capa = video.get("capa") if isinstance(video.get("capa"), dict) else {}
        for candidate in (capa.get("duration"), media.get("videoDuration"), media.get("duration")):
            try:
                value = float(candidate)
            except (TypeError, ValueError):
                continue
            if value > 0:
                duration = value
                break

    origin_key = ""
    consumer = video.get("consumer") if isinstance(video.get("consumer"), dict) else {}
    if consumer.get("originVideoKey"):
        origin_key = str(consumer["originVideoKey"]).lstrip("/")
    origin_url = ("https://sns-video-bd.xhscdn.com/" + origin_key) if origin_key else ""
    has_video = bool(media or consumer or formats)
    return {
        "has_video": has_video,
        "duration": round(duration, 2) if duration else None,
        "formats": formats,
        "origin_url": origin_url,
    }


def parse_note_html(html, page_url="", original_url=""):
    """解析笔记页 HTML，返回统一结构的笔记字典（不联网、不落盘）。"""
    page_url = page_url or ""
    # 小红书会把不可浏览/需要登录的页面重定向到 /404 或 /login，先给出明确原因
    if re.search(r"/login\b|website-login", page_url):
        raise NoteFetchError(
            "页面跳转到登录页，需要登录 Cookie",
            hint="浏览器登录小红书后导出 cookies：--cookies <cookies.txt>，或 --cookie \"a1=...; web_session=...\"")
    if re.search(r"/404\b|error_code=|website-login/error", page_url):
        raise NoteFetchError(
            "笔记无法浏览（可能已删除、仅自己可见、触发风控 / 需要登录，或链接缺少 xsec_token）",
            hint="从 App/网页的「分享 → 复制链接」重新获取完整链接（带 xsec_token）；"
                 "仍失败请用 --cookies <cookies.txt> 或 --cookie \"a1=...; web_session=...\" 带登录态重试")
    state = extract_initial_state(html)
    note_id = ""
    match = re.search(r"/(?:explore|discovery/item)/([0-9a-fA-F]{24})", page_url or "")
    if match:
        note_id = match.group(1).lower()
    key, note = _pick_note(state, note_id)
    if not note:
        raise NoteFetchError(
            "未找到笔记内容（可能已删除、仅登录可见，或分享的是专栏/视频以外的页面）",
            hint="在浏览器确认链接可打开；需要登录时用 --cookies 传入 cookies.txt")

    real_id = (note.get("noteId") or key or note_id or "").lower()
    user = note.get("user") if isinstance(note.get("user"), dict) else {}
    author = user.get("nickname") or user.get("nickName") or user.get("name") or "未知作者"
    images = _normalize_images(note.get("imageList"))
    video = _parse_video(note)
    has_video = video["has_video"]
    note_type = "video" if has_video else "image"
    tags = [item.get("name") for item in (note.get("tagList") or [])
            if isinstance(item, dict) and item.get("name")]
    upload_date, publish_time = _parse_time(note.get("time"))
    interact = {}
    if isinstance(note.get("interactInfo"), dict):
        for field in ("likedCount", "collectedCount", "commentCount", "shareCount"):
            if note["interactInfo"].get(field) is not None:
                interact[field] = note["interactInfo"].get(field)

    source = original_url or page_url
    webpage = page_url if "xiaohongshu.com" in (page_url or "") else source
    return {
        "id": real_id or "note",
        "note_id": real_id or "note",
        "title": (note.get("title") or "").strip(),
        "desc": (note.get("desc") or "").strip(),
        "author": author,
        "author_id": user.get("userId") or "",
        "publish_time": publish_time,
        "upload_date": upload_date,
        "ip_location": note.get("ipLocation") or "",
        "tags": tags,
        "note_type": note_type,
        "has_video": has_video,
        "duration": video["duration"],
        "video_formats": video["formats"],
        "video_origin_url": video["origin_url"],
        "images": images,
        "interact": interact,
        "webpage_url": webpage,
        "source_url": source,
    }


def _image_ext(content_type, url):
    ctype = (content_type or "").split(";")[0].strip().lower()
    if ctype in _CTYPE_EXT:
        return _CTYPE_EXT[ctype]
    suffix = Path((url or "").split("?")[0]).suffix.lower()
    if suffix in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".heic"):
        return ".jpg" if suffix == ".jpeg" else suffix
    return ".jpg"


def _load(url, cookie=None, cookies_file=None, timeout=30):
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Referer": "https://www.xiaohongshu.com/",
    }
    cookie_header = (cookie or "").strip()
    if not cookie_header and cookies_file:
        cookie_header = cookie_header_from_file(cookies_file)
    if cookie_header:
        headers["Cookie"] = cookie_header
    data, content_type, final_url = _http_get(url, headers, timeout)
    html = data.decode("utf-8", "replace")
    note = parse_note_html(html, page_url=final_url or url, original_url=url)
    return note, html, final_url or url


def probe_note(url, cookie=None, cookies_file=None, timeout=30):
    """只解析笔记元信息，不下载图片。"""
    note, _, _ = _load(url, cookie, cookies_file, timeout)
    return note


def _build_info(note, image_files=None):
    return {
        "id": note["id"],
        "title": note["title"] or "未命名笔记",
        "uploader": note["author"],
        "uploader_id": note["author_id"],
        "channel": note["author"],
        "webpage_url": note["webpage_url"],
        "original_url": note["source_url"],
        "description": note["desc"],
        "upload_date": note["upload_date"],
        "publish_time": note["publish_time"],
        "tags": note["tags"],
        "note_type": note["note_type"],
        "has_video": note["has_video"],
        "images": note["images"],
        "image_files": list(image_files or []),
        "interact": note["interact"],
        "ip_location": note["ip_location"],
        "duration": note.get("duration"),
        "platform": "xiaohongshu",
        "extractor": "xhs_note",
    }


def fetch_note(url, output_dir, cookie=None, cookies_file=None, download_images=True,
               max_images=None, timeout=30):
    """抓取一条小红书笔记：正文/元信息 → info.json，图片 → <output_dir>/images/。"""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        note, _, _ = _load(url, cookie, cookies_file, timeout)
    except NoteFetchError as exc:
        return {"success": False, "platform": "xiaohongshu", "mode": "note",
                "error": str(exc), "hint": exc.hint}

    image_files, failed = [], []
    warnings = []
    if download_images and note["images"]:
        images_dir = output_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        for stale in images_dir.glob("*"):
            if stale.is_file():
                stale.unlink()
        headers = {"Referer": "https://www.xiaohongshu.com/", "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"}
        targets = note["images"][:max_images] if max_images else note["images"]
        for index, image in enumerate(targets, 1):
            try:
                blob, content_type, _ = _http_get(image["url"], headers, timeout)
            except NoteFetchError as exc:
                failed.append({"index": index, "url": image["url"], "error": str(exc)})
                continue
            if not blob:
                failed.append({"index": index, "url": image["url"], "error": "空响应"})
                continue
            target = images_dir / ("{0:02d}{1}".format(index, _image_ext(content_type, image["url"])))
            target.write_bytes(blob)
            image_files.append(str(target))

    if failed:
        warnings.append("{0} 张图片中有 {1} 张下载失败".format(len(note["images"]), len(failed)))
    if not note["images"] and not note["has_video"]:
        warnings.append("笔记中没有解析到图片，可能页面结构变化或仅登录可见")

    info = _build_info(note, image_files)
    info_path = output_dir / (note["id"] + ".info.json")
    info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")

    payload = {
        "success": True,
        "video_id": note["id"],
        "note_id": note["id"],
        "platform": "xiaohongshu",
        "mode": "note",
        "note_type": note["note_type"],
        "has_video": note["has_video"],
        "duration": note.get("duration"),
        "title": note["title"],
        "author": note["author"],
        "upload_date": note["upload_date"],
        "image_count": len(note["images"]),
        "image_files": image_files,
        "failed_images": failed,
        "warnings": warnings,
        "info_json": str(info_path),
        "output_dir": str(output_dir),
        "files": [str(p) for p in sorted(output_dir.iterdir()) if p.is_file()],
    }
    return payload


def _cookie_header(cookie=None, cookies_file=None):
    header = (cookie or "").strip()
    if not header and cookies_file:
        header = cookie_header_from_file(cookies_file)
    return header


def _effective_height(fmt):
    """视频短边像素（竖屏视频 1080x1920 记 1080）；取不到时退回 height。"""
    width, height = fmt.get("width"), fmt.get("height")
    try:
        if width and height:
            return min(int(width), int(height))
    except (TypeError, ValueError):
        pass
    try:
        return int(height or 0)
    except (TypeError, ValueError):
        return 0


def _codec_rank(fmt):
    codec = "{0} {1}".format(fmt.get("codec") or "", fmt.get("video_codec") or "").lower()
    return 0 if ("h264" in codec or "avc" in codec) else 1


def _select_format(formats, max_height, prefer_small=False):
    """选视频流：video 取不超过 max_height 的最高分辨率（同分辨率优先 h264）；audio 取最小流省流量。"""
    usable = [f for f in (formats or []) if f.get("urls")]
    if not usable:
        return None
    within = [f for f in usable if 0 < _effective_height(f) <= max_height] or usable
    if prefer_small:
        return sorted(within, key=lambda f: (_effective_height(f) or 10 ** 9,
                                             f.get("size") or 10 ** 12,
                                             _codec_rank(f)))[0]
    return sorted(within, key=lambda f: (-(_effective_height(f) or 0),
                                         _codec_rank(f),
                                         -(f.get("video_bitrate") or 0)))[0]


def _download_stream(urls, destination, cookie_header="", timeout=180):
    """按候选 URL 依次下载到 destination；成功返回 {url, bytes}，失败抛 NoteFetchError。"""
    destination = Path(destination)
    last_error = "没有可用的视频流地址"
    for url in urls or []:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        headers = {
            "User-Agent": DESKTOP_UA,
            "Accept": "*/*",
            "Referer": "https://www.xiaohongshu.com/",
        }
        if cookie_header and "xiaohongshu.com" in host:
            headers["Cookie"] = cookie_header
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response, \
                    open(destination, "wb") as handle:
                while True:
                    chunk = response.read(256 * 1024)
                    if not chunk:
                        break
                    handle.write(chunk)
            size = destination.stat().st_size
            if size > 0:
                return {"url": url, "bytes": size}
            last_error = "空响应"
        except (urllib.error.URLError, OSError, ValueError) as exc:
            last_error = "{0}: {1}".format(type(exc).__name__, exc)
        try:
            if destination.exists():
                destination.unlink()
        except OSError:
            pass
    raise NoteFetchError("视频流下载失败：" + last_error,
                         hint="稍后重试；需要登录时用 --cookies / --cookie 传入小红书登录态")


def _extract_audio(source, destination, timeout=600):
    """用 ffmpeg 从视频里抽音频到 m4a（优先直接 copy；失败时转码 AAC）。"""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("未找到 ffmpeg")
    destination = Path(destination)
    base = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(source), "-vn"]
    proc = subprocess.run(base + ["-c:a", "copy", str(destination)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if proc.returncode != 0 or not destination.is_file() or destination.stat().st_size == 0:
        proc = subprocess.run(base + ["-c:a", "aac", "-b:a", "192k", str(destination)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        if proc.returncode != 0 or not destination.is_file() or destination.stat().st_size == 0:
            raise RuntimeError((proc.stderr or "").strip()[-200:] or "ffmpeg 抽音频失败")
    return destination


def _write_info_if_missing(output_dir, note):
    files = sorted(Path(output_dir).glob("*.info.json"))
    if files:
        return str(files[0])
    path = Path(output_dir) / (note["id"] + ".info.json")
    path.write_text(json.dumps(_build_info(note, []), ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


def fetch_media(url, output_dir, mode="audio", max_height=720, cookie=None, cookies_file=None,
                timeout=30, note=None):
    """下载视频笔记的视频 / 音频（直接用笔记数据里的视频流地址，不依赖 yt-dlp）。"""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    if mode not in ("audio", "video"):
        return {"success": False, "platform": "xiaohongshu", "mode": mode,
                "error": "模式无效：只支持 audio / video"}
    if note is None:
        try:
            note, _, _ = _load(url, cookie, cookies_file, timeout)
        except NoteFetchError as exc:
            return {"success": False, "platform": "xiaohongshu", "mode": mode,
                    "error": str(exc), "hint": exc.hint}
    if not note.get("has_video"):
        return {"success": False, "platform": "xiaohongshu", "mode": mode,
                "error": "小红书图文笔记没有音频/视频，无法使用 --audio / --video",
                "hint": "直接去掉 --audio/--video 重跑默认模式，即可抓取正文与图片"}

    formats = note.get("video_formats") or []
    chosen = _select_format(formats, int(max_height or 720), prefer_small=(mode == "audio"))
    urls = list(chosen["urls"]) if chosen else []
    if not urls and note.get("video_origin_url"):
        urls = [note["video_origin_url"]]
    if not urls:
        return {"success": False, "platform": "xiaohongshu", "mode": mode,
                "error": "笔记里没有可下载的视频流地址（可能需要登录或页面结构变化）",
                "hint": "确认链接可在浏览器播放；需要登录时用 --cookies / --cookie 传入小红书登录态"}

    cookie_header = _cookie_header(cookie, cookies_file)
    warnings = []
    info_json = _write_info_if_missing(output_dir, note)
    downloaded = None
    try:
        if mode == "video":
            target = output_dir / (note["id"] + ".mp4")
            downloaded = _download_stream(urls, target, cookie_header)
            video_files, audio_files = [str(target)], []
        else:
            temp = output_dir / (".tmp_" + note["id"] + "_audio.mp4")
            downloaded = _download_stream(urls, temp, cookie_header)
            target = output_dir / (note["id"] + ".m4a")
            try:
                _extract_audio(temp, target)
                if temp.exists():
                    temp.unlink()
                audio_files, video_files = [str(target)], []
            except Exception as exc:  # noqa: BLE001
                # 无 ffmpeg / 抽音频失败：保留完整媒体流并命名为 .m4a（faster-whisper 用 PyAV 仍能解码）
                if target.exists():
                    target.unlink()
                temp.replace(target)
                audio_files, video_files = [str(target)], []
                warnings.append("未能用 ffmpeg 抽取音频（{0}），已保存完整媒体流为 {1}（转写仍可读取）".format(
                    exc, target.name))
    except NoteFetchError as exc:
        return {"success": False, "platform": "xiaohongshu", "mode": mode,
                "error": str(exc), "hint": exc.hint, "warnings": warnings}

    payload = {
        "success": True,
        "video_id": note["id"],
        "note_id": note["id"],
        "platform": "xiaohongshu",
        "mode": mode,
        "output_dir": str(output_dir),
        "files": [str(p) for p in sorted(output_dir.iterdir()) if p.is_file()],
        "info_json": info_json,
        "subtitle_files": [],
        "audio_files": audio_files,
        "video_files": video_files,
        "duration": note.get("duration"),
        "format": {
            "codec": (chosen or {}).get("codec"),
            "width": (chosen or {}).get("width"),
            "height": (chosen or {}).get("height"),
            "quality": (chosen or {}).get("quality_type"),
            "url": (downloaded or {}).get("url"),
        },
        "warnings": warnings,
        "stderr_tail": "",
    }
    return payload


def main():
    parser = argparse.ArgumentParser(description="抓取小红书笔记（图文正文 + 图片 / 视频笔记元信息，纯标准库实现）")
    parser.add_argument("--url", required=True, help="小红书笔记链接（含 xhslink.com 短链）")
    parser.add_argument("--output", required=True, help="输出目录")
    parser.add_argument("--cookies", help="Netscape 格式 cookies.txt 文件路径（提取小红书域）")
    parser.add_argument("--cookie", help='直接给 Cookie 头，如 "a1=xxx; web_session=yyy"')
    parser.add_argument("--skip-images", action="store_true", help="只取元信息与正文，不下载图片")
    parser.add_argument("--timeout", type=int, default=30, help="单次请求超时秒数，默认 30")

    args = parser.parse_args()
    result = fetch_note(
        url=args.url,
        output_dir=args.output,
        cookie=args.cookie,
        cookies_file=args.cookies,
        download_images=not args.skip_images,
        timeout=args.timeout,
    )
    emit(result)
    sys.exit(0 if result.get("success") else 1)


if __name__ == "__main__":
    main()
