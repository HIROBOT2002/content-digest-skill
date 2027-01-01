#!/usr/bin/env python3
"""B站图文抓取（专栏文章 / 图文动态 opus；仅依赖标准库）。

支持链接：
  https://www.bilibili.com/read/cv<数字>
  https://www.bilibili.com/read/mobile?id=<数字>
  https://www.bilibili.com/opus/<数字>（m.bilibili.com 同）
  https://t.bilibili.com/<数字>（旧版动态链接，等价于 opus/<数字>）
  https://b23.tv/<短码>（自动跟随跳转后再识别）

做法：
  1. 读取页面 HTML 里的 window.__INITIAL_STATE__.detail（专栏与图文动态共用 opus 页面），
     解析 modules 中的作者 / 标题 / 话题 / 正文段落（文本 + 图片）/ 互动数据；
  2. 专栏 /read/cv 有时会被服务端切到没有状态的旧版页面（落到 /read/cv<id>/），
     这时回退到 x/article/view?id=<cv> 接口（data.opus.content.paragraphs 与页面同构）；
  3. 写出 <笔记ID>.info.json（字段与 yt-dlp / 小红书 info.json 兼容），
     并把全部图片按原顺序保存到 <output_dir>/images/01.jpg、02.jpg…

需要登录态 / 触发风控时用 --cookies <Netscape cookies.txt> 或 --cookie "SESSDATA=...; bili_jct=..."；
风控常见于机房 / 代理 IP 的专栏接口，可先用 scripts/login_check.py --login 扫码导出 cookies。
"""

import argparse
import datetime
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import DESKTOP_UA, emit, parse_bilibili_note, resolve_short_url  # noqa: E402

API = "https://api.bilibili.com"
CST = datetime.timezone(datetime.timedelta(hours=8))

_CTYPE_EXT = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
    "image/webp": ".webp", "image/gif": ".gif", "image/avif": ".avif",
    "image/heic": ".heic", "image/heif": ".heif",
}

COOKIE_HINT = ("加 --cookies <bilibili cookies.txt>（或 --cookie \"SESSDATA=...; bili_jct=...\"）"
               "用登录态重试；可用 scripts/login_check.py --login 自动扫码导出 cookies")


class NoteFetchError(RuntimeError):
    """抓取/解析失败，带可读的 hint。"""

    def __init__(self, message, hint=""):
        super().__init__(message)
        self.hint = hint


def _base_headers(cookie_header="", referer="https://www.bilibili.com/", extra=None):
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
        if exc.code in (403, 412):
            hint = ("B站接口返回 HTTP {0}（请求被拦截 / 触发风控）：稍等几分钟再试，不要连续重试；"
                    "{1}").format(exc.code, COOKIE_HINT)
        elif exc.code == 404:
            hint = "图文不存在、已删除或链接失效"
        raise NoteFetchError("HTTP {0}：{1}".format(exc.code, url), hint=hint)
    except urllib.error.URLError as exc:
        raise NoteFetchError(
            "网络请求失败：{0}".format(exc.reason),
            hint="检查网络；访问受限时设置 HTTPS_PROXY / HTTP_PROXY 环境变量")


def _api_json(url, headers=None, timeout=30):
    data, _, _ = _http_get(url, headers or _base_headers(referer="https://www.bilibili.com/"), timeout)
    try:
        return json.loads(data.decode("utf-8", "replace"))
    except ValueError:
        raise NoteFetchError("B站接口返回的不是 JSON：{0}（可能触发了风控拦截）".format(url),
                             hint=COOKIE_HINT)


def cookie_header_from_file(path):
    """从 Netscape 格式 cookies.txt 中挑出 B站域名的 cookie，拼成 Cookie 头。"""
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
        if "bilibili.com" in domain or "b23.tv" in domain:
            pairs.append("{0}={1}".format(name, value))
    return "; ".join(pairs)


def _cookie_header(cookie=None, cookies_file=None):
    header = (cookie or "").strip()
    if not header and cookies_file:
        header = cookie_header_from_file(cookies_file)
    return header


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
    """从页面 HTML 中取出 window.__INITIAL_STATE__ 对象；找不到返回 None。"""
    match = re.search(r"window\.__INITIAL_STATE__\s*=\s*", html or "")
    if not match:
        return None
    start = html.find("{", match.end())
    if start < 0:
        return None
    end = html.find("</script>", start)
    chunk = html[start:end if end != -1 else len(html)].strip().rstrip(";").strip()
    try:
        return json.loads(chunk)
    except ValueError:
        pass
    candidate = _replace_undefined(chunk)
    try:
        return json.loads(candidate)
    except ValueError:
        try:
            obj, _ = json.JSONDecoder().raw_decode(candidate)
            return obj
        except ValueError:
            return None


def _fix_url(url):
    url = str(url or "").strip()
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("http://"):
        return "https://" + url[len("http://"):]
    return url


def _pic_entry(url, width=None, height=None):
    return {"url": _fix_url(url), "width": width, "height": height}


def _dedupe_images(images):
    result, seen = [], set()
    for image in images:
        url = (image or {}).get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        result.append(image)
    return result


def _parse_timestamp(value):
    """秒 / 毫秒时间戳 → (yyyymmdd, 'YYYY-MM-DD HH:MM')；失败返回 ('', '')。"""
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


def _parse_pub_time_text(text):
    """'2027年01月01日 14:37' → ('20270101', '2027-01-01 14:37')；失败返回 ('', '')。"""
    match = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:\s*(\d{1,2}):(\d{2}))?", text or "")
    if not match:
        return "", ""
    year, month, day, hour, minute = match.groups()
    try:
        moment = datetime.datetime(int(year), int(month), int(day),
                                   int(hour or 0), int(minute or 0), tzinfo=CST)
    except ValueError:
        return "", ""
    return moment.strftime("%Y%m%d"), moment.strftime("%Y-%m-%d %H:%M")


def _text_from_nodes(nodes):
    parts = []
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        word = node.get("word")
        if isinstance(word, dict) and word.get("words"):
            parts.append(word["words"])
            continue
        rich = node.get("rich")
        if isinstance(rich, dict):
            text = rich.get("text") or rich.get("orig_text")
            if text:
                parts.append(text)
                continue
        formula = node.get("formula")
        if isinstance(formula, dict):
            text = formula.get("text") or formula.get("content") or formula.get("latex")
            if text:
                parts.append(text)
    return "".join(parts)


def _extract_any_text(value):
    """兜底：从列表 / 标题 / 代码等未知段落结构里尽量提取可见文本。"""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(_extract_any_text(item) for item in value)
    if isinstance(value, dict):
        if isinstance(value.get("nodes"), list):
            return _text_from_nodes(value["nodes"])
        if isinstance(value.get("word"), dict):
            return value["word"].get("words") or ""
        if isinstance(value.get("rich"), dict):
            return value["rich"].get("text") or value["rich"].get("orig_text") or ""
        if isinstance(value.get("text"), str):
            return value["text"]
        parts = []
        for key in ("text", "content", "items", "list", "children", "heading", "code", "blockquote"):
            if key in value and value[key] is not None:
                parts.append(_extract_any_text(value[key]))
        return "".join(parts)
    return ""


def _paragraphs_to_content(paragraphs):
    """opus 段落列表 → (正文块列表, 图片列表)。"""
    blocks, images = [], []
    for paragraph in paragraphs or []:
        if not isinstance(paragraph, dict):
            continue
        para_type = paragraph.get("para_type")
        if para_type == 1:
            text = _text_from_nodes((paragraph.get("text") or {}).get("nodes"))
            text = text.strip("\n")
            if text.strip():
                blocks.append(text.strip())
        elif para_type == 2:
            for pic in ((paragraph.get("pic") or {}).get("pics") or []):
                if isinstance(pic, dict) and pic.get("url"):
                    images.append(_pic_entry(pic.get("url"), pic.get("width"), pic.get("height")))
        else:
            text = ""
            for key in ("text", "heading", "list", "code", "blockquote", "link_card"):
                if paragraph.get(key):
                    text = _extract_any_text(paragraph.get(key))
                    if text.strip():
                        break
            if text.strip():
                blocks.append(text.strip())
    return blocks, images


def _parse_opus_modules(detail):
    author, title, topics, top_pics, paragraphs = {}, "", [], [], []
    stat, copyright_text = {}, ""
    for mod in (detail.get("modules") or []):
        if not isinstance(mod, dict):
            continue
        kind = mod.get("module_type")
        if kind == "MODULE_TYPE_AUTHOR":
            author = mod.get("module_author") or {}
        elif kind == "MODULE_TYPE_TITLE":
            title = ((mod.get("module_title") or {}).get("text") or "").strip()
        elif kind == "MODULE_TYPE_TOPIC":
            topic = mod.get("module_topic") or {}
            if topic.get("name"):
                topics.append(topic["name"])
        elif kind == "MODULE_TYPE_TOP":
            display = (mod.get("module_top") or {}).get("display") or {}
            album = display.get("album") or {}
            for pic in (album.get("pics") or []):
                if isinstance(pic, dict) and pic.get("url"):
                    top_pics.append(_pic_entry(pic.get("url"), pic.get("width"), pic.get("height")))
        elif kind == "MODULE_TYPE_CONTENT":
            paragraphs = ((mod.get("module_content") or {}).get("paragraphs") or [])
        elif kind == "MODULE_TYPE_STAT":
            stat = mod.get("module_stat") or {}
        elif kind == "MODULE_TYPE_COPYRIGHT":
            copyright_text = ((mod.get("module_copyright") or {}).get("right_text") or "").strip()
    return {
        "author": author, "title": title, "topics": topics, "top_pics": top_pics,
        "paragraphs": paragraphs, "stat": stat, "copyright_text": copyright_text,
    }


def _interact_from_stat(stat):
    mapping = {
        "like": "like", "comment": "comment", "favorite": "favorite",
        "forward": "share", "share": "share", "coin": "coin", "view": "view",
    }
    interact = {}
    for source, target in mapping.items():
        value = (stat or {}).get(source)
        if isinstance(value, dict) and value.get("count") is not None:
            interact[target] = value.get("count")
    return interact


def _cv_number_from_basic(basic, copyright_text=""):
    basic = basic or {}
    if str(basic.get("article_type")) == "4" and str(basic.get("rid_str") or "").isdigit():
        return str(basic["rid_str"])
    match = re.match(r"cv(\d+)$", copyright_text or "")
    if match:
        return match.group(1)
    return ""


def _first_line(text, limit=40):
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return ""


def _note_from_opus_state(state, page_url, source_url):
    detail = state.get("detail") or {}
    parsed = _parse_opus_modules(detail)
    blocks, content_images = _paragraphs_to_content(parsed["paragraphs"])
    text = "\n\n".join(blocks).strip()
    images = _dedupe_images(parsed["top_pics"] + content_images)
    author = parsed["author"]
    name = (author.get("name") or "").strip()
    mid = author.get("mid") or ""
    upload_date, publish_time = _parse_timestamp(author.get("pub_ts"))
    if not upload_date:
        upload_date, publish_time = _parse_pub_time_text(author.get("pub_time"))
    basic = detail.get("basic") or {}
    opus_id = str(detail.get("id_str") or state.get("id") or "")
    cv_number = _cv_number_from_basic(basic, parsed["copyright_text"])
    if cv_number:
        note_id, content_type = "cv" + cv_number, "article"
    elif opus_id:
        note_id, content_type = "opus" + opus_id, "opus"
    else:
        note_id, content_type = "note", "opus"
    title = parsed["title"] or _first_line(text) or "未命名笔记"
    webpage = ("https://www.bilibili.com/opus/" + opus_id) if opus_id else (page_url or source_url)
    return {
        "id": note_id,
        "note_id": note_id,
        "title": title,
        "text": text,
        "author": name or "未知作者",
        "author_id": str(mid or ""),
        "publish_time": publish_time,
        "upload_date": upload_date,
        "tags": list(dict.fromkeys(parsed["topics"])),
        "content_type": content_type,
        "has_video": False,
        "images": images,
        "interact": _interact_from_stat(parsed["stat"]),
        "webpage_url": webpage,
        "source_url": source_url,
    }


def _note_from_article_api(data, source_url):
    data = data or {}
    author = data.get("author") or {}
    opus = data.get("opus") or {}
    paragraphs = ((opus.get("content") or {}).get("paragraphs") or [])
    blocks, content_images = _paragraphs_to_content(paragraphs)
    text = "\n\n".join(blocks).strip()
    if not text:
        text = _extract_any_text(data.get("content") or "").strip()
    cover_images = []
    for url in (data.get("image_urls") or data.get("origin_image_urls") or []):
        if isinstance(url, str) and url.strip():
            cover_images.append(_pic_entry(url))
    images = _dedupe_images(cover_images + content_images)
    stats = data.get("stats") or {}
    interact = {}
    for source, target in (("like", "like"), ("reply", "comment"), ("favorite", "favorite"),
                           ("share", "share"), ("coin", "coin"), ("view", "view")):
        if stats.get(source) is not None:
            interact[target] = stats.get(source)
    upload_date, publish_time = _parse_timestamp(data.get("publish_time") or data.get("ctime"))
    opus_id = str(opus.get("opus_id") or data.get("dyn_id_str") or "")
    cv_number = str(data.get("id") or "")
    if not cv_number.isdigit():
        cv_number = ""
    if cv_number:
        note_id, content_type = "cv" + cv_number, "article"
    elif opus_id:
        note_id, content_type = "opus" + opus_id, "opus"
    else:
        note_id, content_type = "note", "article"
    title = (data.get("title") or opus.get("title") or "").strip() or _first_line(text) or "未命名笔记"
    tags = []
    topic_info = data.get("topic_info")
    if isinstance(topic_info, dict) and topic_info.get("name"):
        tags.append(topic_info["name"])
    for category in (data.get("categories") or []):
        if isinstance(category, dict) and category.get("name"):
            tags.append(category["name"])
    webpage = ("https://www.bilibili.com/opus/" + opus_id) if opus_id else \
              ("https://www.bilibili.com/read/cv" + cv_number if cv_number else source_url)
    return {
        "id": note_id,
        "note_id": note_id,
        "title": title,
        "text": text,
        "author": (author.get("name") or "").strip() or "未知作者",
        "author_id": str(author.get("mid") or ""),
        "publish_time": publish_time,
        "upload_date": upload_date,
        "tags": list(dict.fromkeys(tags)),
        "content_type": content_type,
        "has_video": False,
        "images": images,
        "interact": interact,
        "webpage_url": webpage,
        "source_url": source_url,
    }


def _fetch_article_api(cv_number, cookie_header, timeout):
    url = "{0}/x/article/view?id={1}".format(API, cv_number)
    payload = _api_json(url, _base_headers(cookie_header, "https://www.bilibili.com/read/"), timeout)
    code = payload.get("code")
    if code == 0 and isinstance(payload.get("data"), dict):
        return payload["data"]
    message = payload.get("message") or ""
    if code in (-352, -401, -412, -799):
        raise NoteFetchError(
            "B站专栏接口（x/article/view）返回 {0}（{1}），触发风控".format(code, message),
            hint="不要连续重试；" + COOKIE_HINT)
    if code in (-404, 62002, 62004):
        raise NoteFetchError("专栏 cv{0} 不存在、已删除或仅登录可见（code {1}）".format(cv_number, code),
                             hint="确认链接可在浏览器打开；需要登录时用 --cookies 传入 cookies.txt")
    raise NoteFetchError("B站专栏接口（x/article/view）失败：code={0} {1}".format(code, message),
                         hint=COOKIE_HINT)


def _load_note(target, source_url, cookie_header, timeout, warnings):
    """按目标类型抓取并解析成统一 note 字典。"""
    kind = target["kind"]
    page_url = target["url"]
    headers = _base_headers(cookie_header, "https://www.bilibili.com/")

    if kind == "article":
        cv_number = target["id"][2:]
        page_error = None
        try:
            data, _, _ = _http_get(page_url, headers, timeout)
            html = data.decode("utf-8", "replace")
            state = extract_initial_state(html)
            if isinstance(state, dict) and isinstance(state.get("detail"), dict):
                detail = state["detail"]
                if detail.get("modules"):
                    return _note_from_opus_state(state, target.get("url"), source_url)
            warnings.append("专栏页面没有 __INITIAL_STATE__（旧版页面壳或已下架），已改用专栏接口读取")
        except NoteFetchError as exc:
            page_error = exc
        try:
            data = _fetch_article_api(cv_number, cookie_header, timeout)
            return _note_from_article_api(data, source_url)
        except NoteFetchError:
            if page_error is not None:
                raise page_error
            raise

    # opus / 动态
    data, _, final_url = _http_get(page_url, headers, timeout)
    html = data.decode("utf-8", "replace")
    state = extract_initial_state(html)
    if not isinstance(state, dict):
        raise NoteFetchError(
            "页面中没有 __INITIAL_STATE__（可能已删除、仅登录可见，或 B站页面结构已变化）",
            hint="先确认链接可在浏览器打开；需要登录时用 --cookies 传入 cookies.txt")
    detail = state.get("detail") or {}
    if not isinstance(detail, dict) or not detail.get("modules"):
        raise NoteFetchError(
            "未找到图文内容（可能已删除、仅登录可见，或链接不是图文动态）",
            hint="确认链接是 /opus/<id> 或 /read/cv<id> 形式的图文；需要登录时用 --cookies 传入 cookies.txt")
    return _note_from_opus_state(state, final_url or page_url, source_url)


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
    """抓取一篇 B站图文：正文/元信息 → <笔记ID>.info.json，图片 → <output_dir>/images/。"""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    warnings = []
    target = parse_bilibili_note(url)
    if target is None and "b23.tv" in (url or "").lower():
        resolved = resolve_short_url(url, timeout=min(timeout, 15))
        target = parse_bilibili_note(resolved)
    if target is None:
        return {"success": False, "platform": "bilibili", "mode": "note",
                "error": "不是 B站图文链接（需要 /read/cv… 或 /opus/… 链接）",
                "hint": "B站视频请用默认模式下载字幕；图文请给 https://www.bilibili.com/read/cv<id> "
                        "或 https://www.bilibili.com/opus/<id> 链接"}

    cookie_header = _cookie_header(cookie, cookies_file)
    try:
        note = _load_note(target, url, cookie_header, timeout, warnings)
    except NoteFetchError as exc:
        return {"success": False, "platform": "bilibili", "mode": "note",
                "error": str(exc), "hint": exc.hint, "warnings": warnings}

    image_files, failed = [], []
    if download_images and note["images"]:
        images_dir = output_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        for stale in images_dir.glob("*"):
            if stale.is_file():
                stale.unlink()
        # 图片在 hdslb.com CDN 上，公开可读，不带 B站登录 cookies
        headers = _base_headers("", "https://www.bilibili.com/",
                                {"Accept": "image/avif,image/webp,image/*,*/*;q=0.8"})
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
        "has_video": False,
        "images": note["images"],
        "image_files": image_files,
        "interact": note["interact"],
        "duration": None,
        "platform": "bilibili",
        "extractor": "bili_note",
    }
    info_path = output_dir / (note["id"] + ".info.json")
    info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")

    payload = {
        "success": True,
        "video_id": note["id"],
        "note_id": note["id"],
        "platform": "bilibili",
        "mode": "note",
        "content_type": note["content_type"],
        "note_type": info["note_type"],
        "has_video": False,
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
    parser = argparse.ArgumentParser(description="抓取 B站图文（专栏 / 图文动态 opus；正文 + 图片，纯标准库实现）")
    parser.add_argument("--url", required=True, help="B站图文链接（read/cv、read/mobile?id=、opus、t.bilibili、b23.tv）")
    parser.add_argument("--output", required=True, help="输出目录")
    parser.add_argument("--cookies", help="Netscape 格式 cookies.txt 文件路径（提取 B站域）")
    parser.add_argument("--cookie", help='直接给 Cookie 头，如 "SESSDATA=...; bili_jct=..."')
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
