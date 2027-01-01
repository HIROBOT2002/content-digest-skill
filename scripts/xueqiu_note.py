#!/usr/bin/env python3
"""雪球图文帖抓取（仅依赖标准库）。

支持链接：https://xueqiu.com/<用户ID>/<帖子ID>（www.xueqiu.com 同，query 忽略；其他雪球页面不支持）。

做法：读取帖子页 HTML 里的 `window.SNOWMAN_STATUS = {...}`（完整状态 JSON，含全文与图片列表），
把 HTML 正文（<br/>、<p>、<a>、&nbsp; 等）转成纯文本，按原顺序把图片下载到
<output_dir>/images/01.jpg、02.jpg…，并写出 <xq帖子ID>.info.json（字段与 yt-dlp / 小红书 info.json 兼容）。

公开帖通常无需登录；若页面提示登录或触发风控，可用 --cookies <Netscape cookies.txt> 或
--cookie "xq_a_token=...; ..." 传入登录态。
"""

import argparse
import datetime
import json
import re
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import DESKTOP_UA, emit, parse_xueqiu_note  # noqa: E402

CST = datetime.timezone(datetime.timedelta(hours=8))

_CTYPE_EXT = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
    "image/webp": ".webp", "image/gif": ".gif", "image/avif": ".avif",
    "image/heic": ".heic", "image/heif": ".heif",
}

COOKIE_HINT = ("浏览器登录雪球后导出 Netscape cookies.txt，用 --cookies <文件> 或 "
               "--cookie \"xq_a_token=...; ...\" 重试")


class NoteFetchError(RuntimeError):
    """抓取/解析失败，带可读的 hint。"""

    def __init__(self, message, hint=""):
        super().__init__(message)
        self.hint = hint


def _base_headers(cookie_header="", referer="https://xueqiu.com/", extra=None):
    headers = {
        "User-Agent": DESKTOP_UA,
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
        "Referer": referer,
    }
    if cookie_header:
        headers["Cookie"] = cookie_header
    if extra:
        headers.update(extra)
    return headers


def _http_get(url, headers=None, timeout=30):
    """GET 一个 URL，返回 (bytes, content_type, final_url)。测试里可替换此函数做离线 mock。"""
    request = urllib.request.Request(url, headers=headers or _base_headers())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read()
            content_type = response.headers.get("Content-Type", "") if response.headers else ""
            return data, content_type, response.geturl()
    except urllib.error.HTTPError as exc:
        hint = ""
        if exc.code in (401, 403, 412):
            hint = "可能需要登录或触发风控：" + COOKIE_HINT
        elif exc.code == 404:
            hint = "帖子不存在、已删除或链接失效"
        raise NoteFetchError("HTTP {0}：{1}".format(exc.code, url), hint=hint)
    except urllib.error.URLError as exc:
        raise NoteFetchError(
            "网络请求失败：{0}".format(exc.reason),
            hint="检查网络；访问受限时设置 HTTPS_PROXY / HTTP_PROXY 环境变量")


def cookie_header_from_file(path):
    """从 Netscape 格式 cookies.txt 中挑出雪球域名的 cookie，拼成 Cookie 头。"""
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
        if "xueqiu.com" in domain:
            pairs.append("{0}={1}".format(name, value))
    return "; ".join(pairs)


def _cookie_header(cookie=None, cookies_file=None):
    header = (cookie or "").strip()
    if not header and cookies_file:
        header = cookie_header_from_file(cookies_file)
    return header


class _HTMLTextExtractor(HTMLParser):
    """把帖子 HTML 正文转成保留段落 / 列表的纯文本。"""

    BLOCK_TAGS = ("p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "section")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.parts.append("\n")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")
        elif tag == "img":
            alt = dict(attrs).get("alt") or ""
            if alt.strip():
                self.parts.append(alt.strip())

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(value):
    """雪球正文 HTML → 纯文本（保留段落与列表，去掉标签与多余空白）。"""
    if not value:
        return ""
    parser = _HTMLTextExtractor()
    parser.feed(str(value))
    parser.close()
    text = "".join(parser.parts)
    text = text.replace("\xa0", " ").replace("\u200b", "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    out, blank = [], False
    for line in lines:
        if line:
            out.append(line)
            blank = False
        elif out and not blank:
            out.append("")
            blank = True
    return "\n".join(out).strip()


def _fix_url(url):
    url = str(url or "").strip()
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("http://"):
        return "https://" + url[len("http://"):]
    return url


def extract_status(html):
    """从帖子页 HTML 中取出 window.SNOWMAN_STATUS 对象；找不到返回 None。"""
    match = re.search(r"window\.SNOWMAN_STATUS\s*=\s*", html or "")
    if not match:
        return None
    start = html.find("{", match.end())
    if start < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(html[start:])
        return obj if isinstance(obj, dict) else None
    except ValueError:
        return None


def _parse_timestamp(value):
    """毫秒 / 秒时间戳 → (yyyymmdd, 'YYYY-MM-DD HH:MM')；失败返回 ('', '')。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "", ""
    if number <= 0:
        return "", ""
    if number > 1e12:
        number /= 1000.0
    try:
        moment = datetime.datetime.fromtimestamp(number, CST)
    except (OverflowError, OSError, ValueError):
        return "", ""
    return moment.strftime("%Y%m%d"), moment.strftime("%Y-%m-%d %H:%M")


def _first_line(text, limit=40):
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return ""


def _parse_images(status):
    """从 pic / pic_sizes / image_info_list 还原图片列表（去缩略后缀、按原顺序）。"""
    raw = status.get("pic") or ""
    urls = []
    for item in str(raw).split(","):
        item = item.strip()
        if not item:
            continue
        # 去掉雪球图片服务的缩略 / 裁剪后缀（如 !thumb.jpg）
        item = item.split("!", 1)[0].strip()
        if item:
            urls.append(_fix_url(item))
    sizes = status.get("pic_sizes") or []
    info_list = status.get("image_info_list") or []
    images, seen = [], set()
    for index, url in enumerate(urls):
        if url in seen:
            continue
        seen.add(url)
        size = sizes[index] if index < len(sizes) and isinstance(sizes[index], dict) else {}
        width, height = size.get("width"), size.get("height")
        extra = info_list[index] if index < len(info_list) and isinstance(info_list[index], dict) else {}
        if width is None:
            width = extra.get("width")
        if height is None:
            height = extra.get("height")
        images.append({"url": url, "width": width, "height": height})
    if not images and info_list:
        for item in info_list:
            if not isinstance(item, dict) or not item.get("filename"):
                continue
            url = _fix_url("https://xqimg.imedao.com/" + str(item["filename"]))
            if url in seen:
                continue
            seen.add(url)
            images.append({"url": url, "width": item.get("width"), "height": item.get("height")})
    return images


def _parse_tags(status):
    tags = []
    for item in (status.get("tags") or []):
        if isinstance(item, str) and item.strip():
            tags.append(item.strip())
        elif isinstance(item, dict) and item.get("name"):
            tags.append(str(item["name"]))
    if status.get("topic_title"):
        tags.append(str(status["topic_title"]))
    return list(dict.fromkeys(tags))


def _interact(status):
    mapping = {
        "like_count": "like", "reply_count": "comment", "retweet_count": "share",
        "fav_count": "favorite", "view_count": "view",
    }
    result = {}
    for source, target in mapping.items():
        if status.get(source) is not None:
            result[target] = status.get(source)
    return result


def parse_status(status, page_url="", original_url=""):
    """把 SNOWMAN_STATUS 归一化成统一 note 字典（不联网、不落盘）。"""
    status = status or {}
    text = html_to_text(status.get("text")) or html_to_text(status.get("description"))
    title = html_to_text(status.get("title")) or _first_line(text) or "未命名笔记"
    user = status.get("user") if isinstance(status.get("user"), dict) else {}
    author = (user.get("screen_name") or "").strip() or "未知作者"
    author_id = user.get("id") or status.get("user_id") or ""
    upload_date, publish_time = _parse_timestamp(status.get("created_at"))
    images = _parse_images(status)
    status_id = str(status.get("id") or "")
    uid = str(status.get("user_id") or author_id or "")
    webpage = ("https://xueqiu.com/{0}/{1}".format(uid, status_id)) if uid and status_id else \
              (page_url or original_url)
    has_video = bool(status.get("video_info") or status.get("vod_info"))
    return {
        "id": "xq" + status_id if status_id else "xqnote",
        "note_id": "xq" + status_id if status_id else "xqnote",
        "title": title,
        "text": text,
        "author": author,
        "author_id": str(author_id or ""),
        "publish_time": publish_time,
        "upload_date": upload_date,
        "tags": _parse_tags(status),
        "content_type": "article" if status.get("is_column") else "status",
        "has_video": has_video,
        "images": images,
        "interact": _interact(status),
        "webpage_url": webpage,
        "source_url": original_url or page_url,
    }


def _image_ext(content_type, url):
    ctype = (content_type or "").split(";")[0].strip().lower()
    if ctype in _CTYPE_EXT:
        return _CTYPE_EXT[ctype]
    suffix = Path((url or "").split("?")[0]).suffix.lower()
    if suffix in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".heic"):
        return ".jpg" if suffix == ".jpeg" else suffix
    return ".jpg"


def fetch_note(url, output_dir, cookie=None, cookies_file=None, download_images=True,
               max_images=None, timeout=30):
    """抓取一条雪球图文帖：正文/元信息 → <xq帖子ID>.info.json，图片 → <output_dir>/images/。"""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    warnings = []
    target = parse_xueqiu_note(url)
    if target is None:
        return {"success": False, "platform": "xueqiu", "mode": "note",
                "error": "不是雪球图文帖链接（需要 /<用户ID>/<帖子ID> 形式）",
                "hint": "请给具体帖子链接，如 https://xueqiu.com/1234567890/234567890；主页 / 个股页 / 行情页暂不支持"}

    cookie_header = _cookie_header(cookie, cookies_file)
    headers = _base_headers(cookie_header, "https://xueqiu.com/")
    try:
        data, _, final_url = _http_get(target["url"], headers, timeout)
        html = data.decode("utf-8", "replace")
        status = extract_status(html)
        if status is None:
            if re.search(r"/login\b|passport", final_url or ""):
                raise NoteFetchError("雪球页面跳转到登录页，需要登录 Cookie", hint=COOKIE_HINT)
            raise NoteFetchError(
                "未找到帖子内容（可能已删除、仅登录可见，或页面结构已变化）",
                hint="确认链接可在浏览器打开；必要时用 --cookies 传入 cookies.txt")
        note = parse_status(status, final_url or target["url"], url)
    except NoteFetchError as exc:
        return {"success": False, "platform": "xueqiu", "mode": "note",
                "error": str(exc), "hint": exc.hint, "warnings": warnings}

    image_files, failed = [], []
    if download_images and note["images"]:
        images_dir = output_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        for stale in images_dir.glob("*"):
            if stale.is_file():
                stale.unlink()
        # 图片在 xqimg.imedao.com CDN 上，公开可读，不带雪球登录 cookies
        image_headers = _base_headers("", "https://xueqiu.com/",
                                      {"Accept": "image/avif,image/webp,image/*,*/*;q=0.8"})
        targets = note["images"][:max_images] if max_images else note["images"]
        for index, image in enumerate(targets, 1):
            try:
                blob, content_type, _ = _http_get(image["url"], image_headers, timeout)
            except NoteFetchError as exc:
                failed.append({"index": index, "url": image["url"], "error": str(exc)})
                continue
            if not blob:
                failed.append({"index": index, "url": image["url"], "error": "空响应"})
                continue
            target_path = images_dir / ("{0:02d}{1}".format(index, _image_ext(content_type, image["url"])))
            target_path.write_bytes(blob)
            image_files.append(str(target_path))

    if failed:
        warnings.append("{0} 张图片中有 {1} 张下载失败".format(len(note["images"]), len(failed)))
    if not note["images"] and not note["text"]:
        warnings.append("没有解析到正文或图片，可能页面结构变化或仅登录可见")

    info = {
        "id": note["id"],
        "note_id": note["id"],
        "title": note["title"] or "未命名笔记",
        "uploader": note["author"],
        "uploader_id": note["author_id"],
        "channel": note["author"],
        "webpage_url": note["webpage_url"],
        "original_url": note["source_url"],
        "description": note["text"],
        "upload_date": note["upload_date"],
        "publish_time": note["publish_time"],
        "tags": note["tags"],
        "content_type": note["content_type"],
        "note_type": "image" if note["images"] else "text",
        "has_video": note["has_video"],
        "images": note["images"],
        "image_files": image_files,
        "interact": note["interact"],
        "duration": None,
        "platform": "xueqiu",
        "extractor": "xueqiu_note",
    }
    info_path = output_dir / (note["id"] + ".info.json")
    info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")

    payload = {
        "success": True,
        "video_id": note["id"],
        "note_id": note["id"],
        "platform": "xueqiu",
        "mode": "note",
        "content_type": note["content_type"],
        "note_type": info["note_type"],
        "has_video": note["has_video"],
        "title": note["title"],
        "author": note["author"],
        "upload_date": note["upload_date"],
        "char_count": len(note["text"]),
        "image_count": len(note["images"]),
        "image_files": image_files,
        "failed_images": failed,
        "warnings": warnings,
        "info_json": str(info_path),
        "output_dir": str(output_dir),
        "files": [str(p) for p in sorted(output_dir.iterdir()) if p.is_file()],
    }
    return payload


def main():
    parser = argparse.ArgumentParser(description="抓取雪球图文帖（正文 + 图片，纯标准库实现）")
    parser.add_argument("--url", required=True, help="雪球帖子链接（https://xueqiu.com/<用户ID>/<帖子ID>）")
    parser.add_argument("--output", required=True, help="输出目录")
    parser.add_argument("--cookies", help="Netscape 格式 cookies.txt 文件路径（提取雪球域）")
    parser.add_argument("--cookie", help='直接给 Cookie 头，如 "xq_a_token=...; ..."')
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
