#!/usr/bin/env python3
"""把 B站 UP 主投稿 / 合集 / 系列链接展开为视频链接列表（仅依赖标准库）。

支持的链接（识别逻辑见 utils.parse_bilibili_container）：
  UP 主投稿    space.bilibili.com/<mid>、/video、/upload/video
  合集         space.bilibili.com/<mid>/lists/<season_id>?type=season
               space.bilibili.com/<mid>/channel/collectiondetail?sid=<season_id>
  系列         space.bilibili.com/<mid>/lists/<series_id>?type=series
               space.bilibili.com/<mid>/channel/seriesdetail?sid=<series_id>
  合集与系列   space.bilibili.com/<mid>/lists（总览：展开该 UP 主的全部合集与系列）
  /lists/<id> 没带 type（或 type 不是 season/series）时自动判断是合集还是系列。

接口：
  - 合集 / 系列 / 总览：x/polymer/web-space/seasons_series_list、
    x/polymer/web-space/seasons_archives_list、x/series/series、x/series/archives
  - UP 主投稿：x/space/wbi/arc/search（WBI 签名 + 匿名 buvid cookies）。
    该接口对机房/代理 IP 与请求频率很敏感，返回 -352 / HTTP 412 时需用已登录
    B站的 cookies 重试：--cookies-from-browser <browser> / --cookies <cookies.txt> /
    --cookie "SESSDATA=...; bili_jct=..."。

输出 JSON 的 videos[].url 即后续 download.py 要用的视频链接；视频按发布时间排序
（--order asc 旧→新，默认；desc 新→旧；--limit N 取排序后的前 N 个）。
"""

import argparse
import datetime
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import detect_video_platform, emit, format_duration, parse_bilibili_container  # noqa: E402

API = "https://api.bilibili.com"
DESKTOP_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CST = datetime.timezone(datetime.timedelta(hours=8))
REQUEST_TIMEOUT = 20

SPACE_PAGE_SIZE = 30
SEASON_PAGE_SIZE = 30
SERIES_PAGE_SIZE = 30
LISTS_PAGE_SIZE = 20
MAX_PAGES = 100      # 单个列表最多翻 100 页（约 3000 条），防止异常分页死循环
MAX_LISTS = 200      # 总览链接最多展开 200 个合集/系列

# B站 WBI 签名的 mixin key 置换表
WBI_MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
]

# x/space/wbi/arc/search 的网页端指纹参数（与 yt-dlp 一致；缺了更容易被 -352）
DM_PARAMS = {
    "dm_img_list": "[]",
    "dm_img_str": "V2ViR0wgMS4wIChPcGVuR0wgRVMgMi4wIENocm9taXVtKQ",
    "dm_cover_img_str": (
        "QU5HTEUgKEludGVsLCBJbnRlbChSKSBVSEQgR3JhcGhpY3MgNjMwICgweDAwMDAzRTlCKSBEaXJlY3QzRDEx"
        "IHZzXzVfMCBwc181XzAsIEQzRDExKUdvb2dsZSBJbmMuIChJbnRlbC"
    ),
    "dm_img_inter": '{"ds":[],"wh":[0,0,0],"of":[0,0,0]}',
}

COOKIE_HINT = ('用已登录 B站的 cookies 重试：--cookies-from-browser chrome（或 edge/firefox）、'
               '--cookies <cookies.txt>、--cookie "SESSDATA=...; bili_jct=..."')
RISK_HINT = ("UP 主投稿列表接口（x/space/wbi/arc/search）对机房/代理 IP 与请求频率很敏感："
             "稍等几分钟再试，不要连续重试；" + COOKIE_HINT + "；"
             "或改贴该 UP 主的合集 / 系列链接（走另一组接口，通常不受影响）。")
LIST_RISK_HINT = "B站接口触发风控：稍等几分钟再试，不要连续重试；" + COOKIE_HINT + "。"

RISK_CODES = (-352, -401, -412, -799)
KIND_LABELS = {
    "space": "UP 主投稿",
    "season": "合集",
    "series": "系列",
    "list": "合集/系列",
    "lists": "合集与系列",
    "favlist": "收藏夹",
    "unsupported": "空间页面",
}


class BiliLinkError(RuntimeError):
    """展开失败，带可读的 hint 与 B站业务码（若有）。"""

    def __init__(self, message, hint="", code=None):
        super().__init__(message)
        self.hint = hint
        self.code = code


# ---------------------------------------------------------------------------
# HTTP / cookies
# ---------------------------------------------------------------------------

def _base_headers(cookie_header="", referer="https://www.bilibili.com/", extra=None):
    headers = {
        "User-Agent": DESKTOP_UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
        "Referer": referer,
    }
    if cookie_header:
        headers["Cookie"] = cookie_header
    if extra:
        headers.update(extra)
    return headers


def _http_get_json(url, headers=None, timeout=REQUEST_TIMEOUT):
    """GET 并解析 JSON；测试里可替换本函数做离线 mock。"""
    request = urllib.request.Request(url, headers=headers or _base_headers())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            payload = json.loads(exc.read().decode("utf-8", "replace"))
            if isinstance(payload, dict):
                detail = str(payload.get("message") or payload.get("msg") or "")
        except Exception:  # noqa: BLE001 - 读取错误体失败不影响主错误
            pass
        if exc.code == 412:
            raise BiliLinkError(
                "B站接口返回 HTTP 412（请求被拦截，触发风控）" + ("：" + detail if detail else ""),
                hint=RISK_HINT, code=-412)
        raise BiliLinkError(
            "B站接口返回 HTTP {0}{1}".format(exc.code, "：" + detail if detail else ""),
            hint="确认链接有效、稍后再试；" + COOKIE_HINT)
    except urllib.error.URLError as exc:
        raise BiliLinkError(
            "网络请求失败：{0}".format(exc.reason),
            hint="检查网络；访问受限时设置 HTTPS_PROXY / HTTP_PROXY 环境变量")
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise BiliLinkError("B站接口返回了非 JSON 内容（可能被风控页拦截）", hint=RISK_HINT)


def _api_get(url, headers=None, api="B站接口", not_found_hint="", risk_hint=LIST_RISK_HINT):
    """调用 B站 JSON 接口并校验 code，返回 data。"""
    try:
        payload = _http_get_json(url, headers=headers)
    except BiliLinkError as exc:
        if exc.code in RISK_CODES:
            raise BiliLinkError("{0}失败：{1}".format(api, exc), hint=exc.hint or risk_hint, code=exc.code)
        raise BiliLinkError("{0}失败：{1}".format(api, exc), hint=exc.hint, code=exc.code)
    if not isinstance(payload, dict):
        raise BiliLinkError("{0}失败：返回内容格式异常".format(api))
    code = payload.get("code")
    if code == 0:
        data = payload.get("data")
        return data if isinstance(data, dict) else {}
    message = str(payload.get("message") or payload.get("msg") or "未知错误")
    if code in RISK_CODES:
        raise BiliLinkError(
            "{0}失败：B站风控校验未通过（code {1}，{2}）".format(api, code, message),
            hint=risk_hint, code=code)
    if code in (-404, 62002, 62004) and not_found_hint:
        raise BiliLinkError(
            "{0}失败：{1}（code {2}）".format(api, not_found_hint, code),
            hint="检查链接是否完整、内容是否已删除或仅自己可见", code=code)
    raise BiliLinkError("{0}失败：{1}（code {2}）".format(api, message, code), code=code)


def parse_cookie_header(text):
    """把 'SESSDATA=x; bili_jct=y'（或整行 'Cookie: ...'）整理成 Cookie 头。"""
    value = (text or "").strip()
    if value.lower().startswith("cookie:"):
        value = value[len("cookie:"):].strip()
    pairs = []
    for chunk in value.replace("\r", ";").replace("\n", ";").split(";"):
        chunk = chunk.strip()
        if chunk and "=" in chunk:
            pairs.append(chunk)
    return "; ".join(pairs)


def _cookie_header_from_file(path):
    """从 Netscape 格式 cookies.txt 里取 .bilibili.com 的 cookie，拼成 Cookie 头。"""
    pairs = []
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError as exc:
        raise BiliLinkError("读取 cookies 文件失败：{0}".format(exc),
                            hint="确认 --cookies 指向 Netscape 格式的 cookies.txt")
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
        if "bilibili.com" in domain:
            pairs.append("{0}={1}".format(name, value))
    return "; ".join(pairs)


def _cookie_header_from_browser(browser):
    """借 yt-dlp 把浏览器 cookies 导出到临时文件（yt-dlp 退出时自动保存），再读出 B站 部分。"""
    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        raise BiliLinkError(
            "未找到 yt-dlp，无法从浏览器导出 cookies",
            hint="pip install -U yt-dlp，或改用 --cookies <cookies.txt> / --cookie \"SESSDATA=...\"")
    with tempfile.TemporaryDirectory(prefix="content-digest_ck_") as tmp:
        jar = Path(tmp) / "cookies.txt"
        # 传一个无效地址让 yt-dlp 立即失败结束，不发起网络请求；退出时仍会把 cookies 写入 --cookies 文件
        cmd = [yt_dlp, "--cookies-from-browser", browser, "--cookies", str(jar),
               "--simulate", "--skip-download", "--no-warnings", "notaurl"]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=120)
        except (OSError, subprocess.SubprocessError) as exc:
            raise BiliLinkError("调用 yt-dlp 导出浏览器 cookies 失败：{0}".format(exc),
                                hint="确认 yt-dlp 可用，浏览器已关闭或未被占用")
        if not jar.exists():
            tail = ((proc.stderr or "") + (proc.stdout or "")).strip()[-300:]
            raise BiliLinkError(
                "从浏览器导出 cookies 失败：" + (tail or "yt-dlp 未生成 cookies 文件"),
                hint="确认浏览器名与 yt-dlp 支持的一致（chrome/edge/firefox/brave...），"
                     "浏览器正在运行时先关闭它再试")
        header = _cookie_header_from_file(jar)
    if not header:
        raise BiliLinkError(
            "未能从 {0} 读到 B站 cookies".format(browser),
            hint="确认该浏览器已登录 B站；或改用 --cookies <cookies.txt> / --cookie \"SESSDATA=...\"")
    if "SESSDATA=" not in header:
        raise BiliLinkError(
            "从 {0} 导出的 cookies 里没有 B站登录态（缺 SESSDATA）".format(browser),
            hint="先在浏览器里登录 B站再重试；或改用 --cookies <cookies.txt> / --cookie \"SESSDATA=...\"")
    return header


def resolve_cookie_header(cookie=None, cookies_file=None, cookies_from_browser=None):
    """优先级：--cookie 字符串 > --cookies 文件 > --cookies-from-browser。"""
    if cookie:
        header = parse_cookie_header(cookie)
        if not header:
            raise BiliLinkError("--cookie 里没有解析到 k=v 形式的 cookie", hint="示例：--cookie \"SESSDATA=...; bili_jct=...\"")
        return header
    if cookies_file:
        path = Path(cookies_file)
        if not path.exists():
            raise BiliLinkError("cookies 文件不存在: " + str(cookies_file))
        header = _cookie_header_from_file(path)
        if not header:
            raise BiliLinkError(
                "cookies 文件里没有 bilibili.com 的 cookie: " + str(cookies_file),
                hint="用浏览器扩展导出 Netscape 格式的 cookies.txt（需包含 .bilibili.com）")
        return header
    if cookies_from_browser:
        return _cookie_header_from_browser(cookies_from_browser)
    return ""


# ---------------------------------------------------------------------------
# WBI 签名
# ---------------------------------------------------------------------------

def wbi_mixin_key(img_key, sub_key):
    """由 nav 接口的 img_key + sub_key 置换出 32 位 mixin key。"""
    raw = (img_key or "") + (sub_key or "")
    if len(raw) < 64:
        raise BiliLinkError("WBI 密钥长度异常（nav 接口返回的 img_key / sub_key 为空）")
    return "".join(raw[i] for i in WBI_MIXIN_KEY_ENC_TAB)[:32]


def sign_wbi_query(params, mixin_key, now=None):
    """WBI 签名：参数加 wts → 按 key 排序 → 过滤 !'()* → URL 编码 → MD5(query + mixin) 得 w_rid。"""
    merged = dict(params)
    merged["wts"] = int(time.time() if now is None else now)
    filtered = {}
    for key in sorted(merged):
        value = str(merged[key])
        filtered[key] = "".join(ch for ch in value if ch not in "!'()*")
    query = urllib.parse.urlencode(filtered, quote_via=urllib.parse.quote)
    w_rid = hashlib.md5((query + mixin_key).encode("utf-8")).hexdigest()
    return query + "&w_rid=" + w_rid


def _wbi_mixin_key(cookie_header=""):
    # nav 未登录时 code=-101，但 data.wbi_img 仍然可用，所以不校验 code
    payload = _http_get_json(API + "/x/web-interface/nav", headers=_base_headers(cookie_header))
    wbi = ((payload.get("data") or {}).get("wbi_img") or {}) if isinstance(payload, dict) else {}
    img_key = str(wbi.get("img_url") or "").rsplit("/", 1)[-1].split(".")[0]
    sub_key = str(wbi.get("sub_url") or "").rsplit("/", 1)[-1].split(".")[0]
    if not img_key or not sub_key:
        raise BiliLinkError("获取 WBI 签名密钥失败：nav 接口没有返回 wbi_img",
                            hint="稍后重试；" + COOKIE_HINT)
    return wbi_mixin_key(img_key, sub_key)


def _with_buvid(cookie_header):
    """没有 buvid3 时向 finger/spi 要一对匿名 buvid 补进 Cookie 头（失败则原样返回）。"""
    if "buvid3=" in (cookie_header or "").lower():
        return cookie_header
    try:
        payload = _http_get_json(API + "/x/frontend/finger/spi", headers=_base_headers())
    except BiliLinkError:
        return cookie_header
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        return cookie_header
    parts = [part.strip() for part in (cookie_header or "").split(";") if part.strip()]
    for name, key in (("buvid3", "b_3"), ("buvid4", "b_4")):
        value = data.get(key)
        if value:
            parts.append("{0}={1}".format(name, value))
    return "; ".join(parts)


# ---------------------------------------------------------------------------
# 视频条目整理
# ---------------------------------------------------------------------------

def _parse_length(text):
    """'mm:ss' / 'h:mm:ss' → 秒；失败返回 None。"""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return int(text)
    parts = str(text).strip().split(":")
    if not parts or not all(part.strip().isdigit() for part in parts):
        return None
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return total


def _date_text(timestamp):
    if not timestamp:
        return ""
    try:
        return datetime.datetime.fromtimestamp(int(timestamp), CST).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def _make_video(bvid, title, duration=None, pubdate=None, aid=None):
    try:
        duration_value = int(duration) if duration not in (None, "") else None
    except (TypeError, ValueError):
        duration_value = None
    try:
        pubdate_value = int(pubdate) if pubdate not in (None, "") else None
    except (TypeError, ValueError):
        pubdate_value = None
    try:
        aid_value = int(aid) if aid not in (None, "") else None
    except (TypeError, ValueError):
        aid_value = None
    return {
        "bvid": str(bvid),
        "aid": aid_value,
        "title": str(title or "").strip(),
        "url": "https://www.bilibili.com/video/" + str(bvid),
        "duration": duration_value,
        "duration_text": format_duration(duration_value) if duration_value else "",
        "pubdate": pubdate_value,
        "pubdate_text": _date_text(pubdate_value),
    }


def _sort_videos(videos, order="asc"):
    """按发布时间排序；没有发布时间的条目排在最后（保持原顺序）。"""
    def sort_key(video):
        timestamp = video.get("pubdate")
        if timestamp is None:
            return (1, 0)
        return (0, -int(timestamp) if order == "desc" else int(timestamp))
    return sorted(videos, key=sort_key)


# ---------------------------------------------------------------------------
# 各接口
# ---------------------------------------------------------------------------

def fetch_uploader_name(mid, cookie_header=""):
    """UP 主昵称（x/web-interface/card）；失败返回空串，不影响主流程。"""
    try:
        data = _api_get(API + "/x/web-interface/card?mid=" + urllib.parse.quote(str(mid)),
                        headers=_base_headers(cookie_header), api="UP 主信息", risk_hint="")
    except BiliLinkError:
        return ""
    card = data.get("card") if isinstance(data, dict) else None
    return str((card or {}).get("name") or "")


def _fetch_space_page(mid, page_num, mixin_key, cookie_header):
    params = {
        "mid": str(mid), "ps": SPACE_PAGE_SIZE, "pn": page_num, "tid": 0,
        "order": "pubdate", "keyword": "", "platform": "web",
        "web_location": 1550101, "order_avoided": "true",
    }
    params.update(DM_PARAMS)
    url = API + "/x/space/wbi/arc/search?" + sign_wbi_query(params, mixin_key)
    headers = _base_headers(
        cookie_header,
        referer="https://space.bilibili.com/{0}/video".format(mid),
        extra={"Origin": "https://space.bilibili.com"},
    )
    return _api_get(url, headers=headers, api="UP 主投稿列表", risk_hint=RISK_HINT)


def fetch_space_videos(mid, cookie_header="", warnings=None, max_pages=MAX_PAGES):
    """UP 主投稿列表 → (meta, videos)。隐藏合集（meta.attribute=156）会顺带展开成合集视频。"""
    warnings = warnings if warnings is not None else []
    cookie_header = _with_buvid(cookie_header)
    mixin_key = _wbi_mixin_key(cookie_header)
    videos = []
    hidden_collections = []
    uploader = ""
    total = 0
    complete = False
    page_num = 1
    while True:
        data = _fetch_space_page(mid, page_num, mixin_key, cookie_header)
        page = data.get("page") or {}
        total = int(page.get("count") or total or 0)
        page_size = int(page.get("ps") or SPACE_PAGE_SIZE)
        vlist = (data.get("list") or {}).get("vlist") or []
        for item in vlist:
            if not isinstance(item, dict):
                continue
            if item.get("author") and not uploader:
                uploader = str(item.get("author"))
            meta = item.get("meta") or {}
            if meta.get("attribute") == 156 and meta.get("id"):
                hidden_collections.append({
                    "mid": str(item.get("mid") or mid),
                    "id": str(meta.get("id")),
                    "name": str(item.get("title") or meta.get("title") or ""),
                })
                continue
            bvid = item.get("bvid")
            if not bvid:
                continue
            videos.append(_make_video(
                bvid, item.get("title"), _parse_length(item.get("length")),
                item.get("created") or item.get("pubdate"), item.get("aid")))
        if total and page_num * page_size >= total:
            complete = True
            break
        if not vlist:
            complete = True
            break
        if not total and len(vlist) < page_size:
            complete = True
            break
        if page_num >= max_pages:
            break
        page_num += 1
    if not complete:
        warnings.append("UP 主投稿列表超过 {0} 页（共 {1} 条），只展开到第 {2} 页，结果可能不完整".format(
            max_pages, total or "?", page_num))

    for item in hidden_collections:
        try:
            _, sub_videos = fetch_season_videos(item["mid"], item["id"], cookie_header, warnings)
        except BiliLinkError as exc:
            warnings.append("展开隐藏合集「{0}」（season_id={1}）失败：{2}".format(
                item["name"], item["id"], exc))
            continue
        for video in sub_videos:
            video["from"] = {"kind": "season", "id": item["id"], "name": item["name"]}
        videos.extend(sub_videos)

    meta = {"name": uploader, "uploader": uploader, "total": total}
    return meta, videos


def fetch_season_videos(mid, season_id, cookie_header="", warnings=None, max_pages=MAX_PAGES):
    """合集（season）内视频 → (meta, videos)。"""
    warnings = warnings if warnings is not None else []
    videos = []
    meta = {}
    total = 0
    complete = False
    page_num = 1
    while True:
        params = {
            "mid": str(mid), "season_id": str(season_id),
            "page_num": page_num, "page_size": SEASON_PAGE_SIZE,
        }
        url = API + "/x/polymer/web-space/seasons_archives_list?" + urllib.parse.urlencode(params)
        headers = _base_headers(
            cookie_header,
            referer="https://space.bilibili.com/{0}/lists/{1}?type=season".format(mid, season_id))
        data = _api_get(
            url, headers=headers, api="合集视频列表",
            not_found_hint="合集不存在或已删除（season_id={0}）".format(season_id),
            risk_hint=LIST_RISK_HINT)
        meta = data.get("meta") or meta or {}
        page = data.get("page") or {}
        total = int(page.get("total") or total or 0)
        page_size = int(page.get("page_size") or SEASON_PAGE_SIZE)
        archives = data.get("archives") or []
        for item in archives:
            if isinstance(item, dict) and item.get("bvid"):
                videos.append(_make_video(
                    item.get("bvid"), item.get("title"), item.get("duration"),
                    item.get("pubdate"), item.get("aid")))
        if not archives or (total and len(videos) >= total) or len(archives) < page_size:
            complete = True
            break
        if page_num >= max_pages:
            break
        page_num += 1
    if not complete:
        warnings.append("合集 {0} 超过 {1} 页（共 {2} 条），只展开到第 {3} 页，结果可能不完整".format(
            season_id, max_pages, total or "?", page_num))
    result_meta = {
        "name": str(meta.get("name") or meta.get("title") or ""),
        "title": str(meta.get("title") or ""),
        "mid": str(meta.get("mid") or mid),
        "total": total or int(meta.get("total") or 0),
    }
    return result_meta, videos


def fetch_series_videos(mid, series_id, cookie_header="", warnings=None, max_pages=MAX_PAGES):
    """系列（series）内视频 → (meta, videos)。"""
    warnings = warnings if warnings is not None else []
    meta = {}
    try:
        meta_data = _api_get(
            API + "/x/series/series?series_id=" + urllib.parse.quote(str(series_id)),
            headers=_base_headers(cookie_header), api="系列信息", risk_hint=LIST_RISK_HINT)
        if isinstance(meta_data.get("meta"), dict):
            meta = meta_data["meta"]
    except BiliLinkError as exc:
        if exc.code in RISK_CODES:
            raise
        warnings.append("读取系列信息失败（继续展开视频列表）：{0}".format(exc))

    videos = []
    total = int(meta.get("total") or 0)
    complete = False
    page_num = 1
    while True:
        params = {
            "mid": str(mid), "series_id": str(series_id),
            "pn": page_num, "ps": SERIES_PAGE_SIZE,
        }
        url = API + "/x/series/archives?" + urllib.parse.urlencode(params)
        headers = _base_headers(
            cookie_header,
            referer="https://space.bilibili.com/{0}/lists/{1}?type=series".format(mid, series_id))
        data = _api_get(
            url, headers=headers, api="系列视频列表",
            not_found_hint="系列不存在或已删除（series_id={0}）".format(series_id),
            risk_hint=LIST_RISK_HINT)
        page = data.get("page") or {}
        total = int(page.get("total") or total or 0)
        page_size = int(page.get("size") or SERIES_PAGE_SIZE)
        archives = data.get("archives") or []
        for item in archives:
            if isinstance(item, dict) and item.get("bvid"):
                videos.append(_make_video(
                    item.get("bvid"), item.get("title"), item.get("duration"),
                    item.get("pubdate"), item.get("aid")))
        if not archives or (total and len(videos) >= total) or len(archives) < page_size:
            complete = True
            break
        if page_num >= max_pages:
            break
        page_num += 1
    if not complete:
        warnings.append("系列 {0} 超过 {1} 页（共 {2} 条），只展开到第 {3} 页，结果可能不完整".format(
            series_id, max_pages, total or "?", page_num))
    result_meta = {
        "name": str(meta.get("name") or ""),
        "title": str(meta.get("name") or ""),
        "description": str(meta.get("description") or ""),
        "mid": str(meta.get("mid") or mid),
        "total": total or int(meta.get("total") or 0),
    }
    return result_meta, videos


def iter_lists(mid, cookie_header="", warnings=None, max_pages=MAX_PAGES):
    """遍历 UP 主的合集与系列（seasons_series_list 分页），yield 列表摘要 dict。"""
    warnings = warnings if warnings is not None else []
    page_num = 1
    yielded = 0
    while page_num <= max_pages:
        params = {"mid": str(mid), "page_num": page_num, "page_size": LISTS_PAGE_SIZE}
        url = API + "/x/polymer/web-space/seasons_series_list?" + urllib.parse.urlencode(params)
        headers = _base_headers(
            cookie_header, referer="https://space.bilibili.com/{0}/lists".format(mid))
        data = _api_get(url, headers=headers, api="合集与系列列表", risk_hint=LIST_RISK_HINT)
        items = data.get("items_lists") or {}
        page = items.get("page") or {}
        total = int(page.get("total") or 0)
        seasons = items.get("seasons_list") or []
        series = items.get("series_list") or []
        for kind, entries, id_key in (("season", seasons, "season_id"), ("series", series, "series_id")):
            for entry in entries:
                list_meta = (entry or {}).get("meta") or {}
                list_id = list_meta.get(id_key)
                if list_id in (None, ""):
                    continue
                yielded += 1
                yield {
                    "kind": kind,
                    "id": str(list_id),
                    "name": str(list_meta.get("name") or list_meta.get("title") or ""),
                    "title": str(list_meta.get("title") or ""),
                    "mid": str(list_meta.get("mid") or mid),
                    "total": int(list_meta.get("total") or 0),
                }
        if not seasons and not series:
            return
        if total and yielded >= total:
            return
        if len(seasons) + len(series) < LISTS_PAGE_SIZE:
            return
        page_num += 1
    warnings.append("合集与系列列表超过 {0} 页，可能不完整".format(max_pages))


def _resolve_list_kind(mid, list_id, cookie_header, warnings):
    """/lists/<id> 没带 type 时，查该 UP 主的合集/系列列表判断类型。返回 (kind, name) 或 (None, "")。"""
    try:
        for info in iter_lists(mid, cookie_header, warnings):
            if info["id"] == str(list_id):
                return info["kind"], info["name"]
    except BiliLinkError:
        return None, ""
    return None, ""


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def expand_bilibili_link(url, order="asc", limit=0, cookie_header="", warnings=None):
    """展开一个 B站聚合链接，返回 JSON 可序列化的 payload（不抛异常）。"""
    warnings = warnings if warnings is not None else []
    container = parse_bilibili_container(url)
    if not container:
        if "b23.tv" in (url or "").lower():
            return {
                "success": False, "url": url,
                "error": "这不是 UP 主空间 / 合集 / 系列链接",
                "hint": "b23.tv 是短链：先在浏览器打开拿到完整地址；若跳转到单个视频，直接用 download.py 即可",
            }
        if detect_video_platform(url) == "bilibili":
            return {
                "success": False, "url": url,
                "error": "这不是 UP 主空间 / 合集 / 系列链接",
                "hint": "单个视频直接用 download.py 即可；expand_links.py 只接受 space.bilibili.com/<mid>（/video、/lists…）这类聚合链接",
            }
        return {
            "success": False, "url": url,
            "error": "不支持的链接：expand_links.py 仅支持 B站 UP 主空间 / 合集 / 系列链接",
            "hint": "支持 space.bilibili.com/<mid>（/video）、/lists/<id>?type=season|series、/channel/collectiondetail|seriesdetail?sid=",
        }
    kind = container["kind"]
    if kind in ("favlist", "unsupported"):
        if kind == "favlist":
            error = "B站收藏夹链接暂不支持批量展开"
            hint = "请改用 UP 主投稿 / 合集 / 系列链接，或逐个粘贴视频链接"
        else:
            error = "暂不支持该 B站空间页面（{0}）".format(container.get("page") or kind)
            hint = "请改用 UP 主投稿（space.bilibili.com/<mid> 或 /video）、合集、系列或合集与系列总览（/lists）链接"
        return {"success": False, "url": url, "error": error, "hint": hint}

    mid = container["mid"]
    list_id = container.get("id", "")
    source = {
        "url": url,
        "kind": kind,
        "label": KIND_LABELS.get(kind, kind),
        "mid": mid,
        "id": list_id or None,
        "name": "",
        "title": "",
        "uploader": "",
    }
    try:
        videos = []
        lists = None
        total = 0
        if kind == "space":
            meta, videos = fetch_space_videos(mid, cookie_header, warnings)
            uploader = meta.get("uploader") or ""
            if not uploader:
                uploader = fetch_uploader_name(mid, cookie_header)
            source["name"] = uploader
            source["uploader"] = uploader
            total = int(meta.get("total") or 0)
            source["total"] = total
        elif kind == "list":
            resolved_kind, resolved_name = _resolve_list_kind(mid, list_id, cookie_header, warnings)
            meta = {}
            if resolved_kind == "series":
                meta, videos = fetch_series_videos(mid, list_id, cookie_header, warnings)
                kind = "series"
            else:
                try:
                    meta, videos = fetch_season_videos(mid, list_id, cookie_header, warnings)
                    kind = "season"
                except BiliLinkError as exc:
                    if resolved_kind is None and exc.code in (-404, 62002, 62004):
                        meta, videos = fetch_series_videos(mid, list_id, cookie_header, warnings)
                        kind = "series"
                    else:
                        raise
                if resolved_kind is None and kind == "season" and not videos:
                    # 系列不存在时接口返回 code 0 + 空列表，再按系列试一次
                    try:
                        series_meta, series_videos = fetch_series_videos(
                            mid, list_id, cookie_header, warnings)
                    except BiliLinkError:
                        series_videos = []
                    if series_videos:
                        meta, videos, kind = series_meta, series_videos, "series"
            source["kind"] = kind
            source["label"] = KIND_LABELS.get(kind, kind)
            source["name"] = str(meta.get("name") or resolved_name or "")
            source["title"] = str(meta.get("title") or "")
            uploader = fetch_uploader_name(mid, cookie_header)
            source["uploader"] = uploader
            total = int(meta.get("total") or 0)
            source["total"] = total
        elif kind in ("season", "series"):
            if kind == "season":
                meta, videos = fetch_season_videos(mid, list_id, cookie_header, warnings)
            else:
                meta, videos = fetch_series_videos(mid, list_id, cookie_header, warnings)
            source["name"] = str(meta.get("name") or "")
            source["title"] = str(meta.get("title") or "")
            uploader = fetch_uploader_name(mid, cookie_header)
            source["uploader"] = uploader
            total = int(meta.get("total") or 0)
            source["total"] = total
        elif kind == "lists":
            all_lists = []
            for info in iter_lists(mid, cookie_header, warnings):
                all_lists.append(info)
                if len(all_lists) >= MAX_LISTS:
                    break
            if len(all_lists) >= MAX_LISTS:
                warnings.append("合集与系列数量达到上限 {0} 个，只展开前 {0} 个".format(MAX_LISTS))
            lists = all_lists
            seen = set()
            for info in all_lists:
                try:
                    if info["kind"] == "season":
                        _, sub_videos = fetch_season_videos(info["mid"], info["id"], cookie_header, warnings)
                    else:
                        _, sub_videos = fetch_series_videos(info["mid"], info["id"], cookie_header, warnings)
                except BiliLinkError as exc:
                    warnings.append("展开{0}「{1}」（id={2}）失败：{3}".format(
                        KIND_LABELS.get(info["kind"], info["kind"]), info["name"], info["id"], exc))
                    continue
                for video in sub_videos:
                    if video["bvid"] in seen:
                        continue
                    seen.add(video["bvid"])
                    video["from"] = {"kind": info["kind"], "id": info["id"], "name": info["name"]}
                    videos.append(video)
            uploader = fetch_uploader_name(mid, cookie_header)
            source["name"] = uploader
            source["uploader"] = uploader
            total = sum(int(info.get("total") or 0) for info in all_lists)
            source["total"] = total

        if not videos:
            return {
                "success": False,
                "url": url,
                "source": source,
                "error": "没有抽取到任何视频",
                "hint": "确认该{0}里已有公开视频；合集/系列为空、UP 主没有公开投稿或内容仅自己可见时都会这样".format(
                    KIND_LABELS.get(kind, "列表")),
                "warnings": warnings,
            }

        videos = _sort_videos(videos, order)
        full_count = len(videos)
        if limit and limit > 0:
            videos = videos[:limit]
        result_videos = []
        for index, video in enumerate(videos, 1):
            entry = {"index": index}
            entry.update(video)
            result_videos.append(entry)

        payload = {
            "success": True,
            "source": source,
            "order": order,
            "count": len(result_videos),
            "total": total,
            "truncated": bool(limit and limit > 0 and full_count > limit),
            "videos": result_videos,
            "warnings": warnings,
        }
        if lists is not None:
            payload["lists"] = lists
        return payload
    except BiliLinkError as exc:
        return {"success": False, "url": url, "source": source, "error": str(exc), "hint": exc.hint}


def main():
    parser = argparse.ArgumentParser(
        description="把 B站 UP 主投稿 / 合集 / 系列链接展开为视频链接列表（JSON 输出，供 download.py 逐个处理）")
    parser.add_argument("--url", required=True, help="B站 UP 主空间 / 合集 / 系列 / 合集与系列总览链接")
    parser.add_argument("--order", choices=["asc", "desc"], default="asc",
                        help="按发布时间排序：asc 旧→新（默认），desc 新→旧")
    parser.add_argument("--limit", type=int, default=0,
                        help="只输出排序后的前 N 个视频（默认 0=全部）")
    parser.add_argument("--cookies", help="cookies.txt 文件路径（Netscape 格式，取 .bilibili.com 的 cookie）")
    parser.add_argument("--cookie", help='直接给 Cookie 头，如 "SESSDATA=...; bili_jct=...; buvid3=..."')
    parser.add_argument("--cookies-from-browser",
                        help="从浏览器导出 B站 cookies：chrome/edge/firefox/brave...（调用 yt-dlp）")

    args = parser.parse_args()
    try:
        cookie_header = resolve_cookie_header(
            cookie=args.cookie, cookies_file=args.cookies,
            cookies_from_browser=args.cookies_from_browser)
    except BiliLinkError as exc:
        emit({"success": False, "url": args.url, "error": str(exc), "hint": exc.hint})
        sys.exit(1)

    result = expand_bilibili_link(
        args.url, order=args.order, limit=max(0, args.limit or 0),
        cookie_header=cookie_header, warnings=[])
    emit(result)
    sys.exit(0 if result.get("success") else 1)


if __name__ == "__main__":
    main()
