#!/usr/bin/env python3
"""B站登录态 cookies 一键导入、校验与投稿列表接口实测。

背景：UP 主投稿列表接口（x/space/wbi/arc/search）常被 B 站风控（code -352 / HTTP 412）。
把浏览器里导出的 cookies 交给本脚本，它会：
  1. 解析 cookies：Netscape cookies.txt / 浏览器扩展导出的 JSON（EditThisCookie、Cookie-Editor 等）/
     Cookie 头文本，只保留 bilibili.com 域；
  2. 规范化为 Netscape 文件保存到 <技能目录>/assets/cookies/bilibili.txt（已在 .gitignore 中；
     --save 可改、--no-save 关闭），之后 expand_links.py / batch_prepare.py / download.py
     直接 --cookies <该文件> 即可；不带任何 cookie 参数时默认就读这个文件；
  3. 调 x/web-interface/nav 校验登录态（isLogin / uname / mid）；
  4. 可选 --test-space <mid 或空间链接>：带 cookies 实测投稿列表接口（默认只取第 1 页，--pages 可调），
     --compare-anonymous 再用匿名请求测一次做对比；
  5. 可选 --login：不用手动导出——用 Playwright + 系统已装 Edge/Chrome 的独立资料目录打开 B站登录页，
     首次扫码登录一次，脚本自动导出并保存 cookies；之后登录态有效时无头复用、免扫码。

输出 JSON 不包含任何 cookie 值（只列字段名与是否存在 SESSDATA / bili_jct / DedeUserID）；
退出码 0 表示登录态有效，且（若传了 --test-space）投稿列表接口实测成功。
"""

import argparse
import json
import os
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import expand_links  # noqa: E402
from utils import emit, parse_bilibili_container  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SAVE_PATH = SKILL_DIR / "assets" / "cookies" / "bilibili.txt"
DEFAULT_PROFILE_DIR = SKILL_DIR / "assets" / "cookies" / "browser-profile"
NAV_URL = "https://api.bilibili.com/x/web-interface/nav"


class BrowserLoginError(RuntimeError):
    """--login 自动登录 / 导出失败。"""


def cookie_items_from_playwright(cookies):
    """把 Playwright context.cookies() 的结果转成本模块的 cookie 项（只保留 bilibili.com 域）。"""
    items = []
    seen = set()
    for row in cookies or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        domain = str(row.get("domain") or "")
        if not name or not _is_bili_domain(domain) or name in seen:
            continue
        seen.add(name)
        try:
            expires = max(0, int(float(row.get("expires") or 0)))
        except (TypeError, ValueError):
            expires = 0
        items.append(_item(
            name, row.get("value", ""), domain, row.get("path") or "/",
            bool(row.get("secure")), expires, bool(row.get("httpOnly"))))
    return items


def _env_browser_proxy():
    """把环境里的 HTTPS_PROXY / HTTP_PROXY 转成 Playwright 的 proxy 配置（浏览器不一定继承环境变量）。"""
    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        value = os.environ.get(key)
        if not value:
            continue
        parsed = urllib.parse.urlparse(value)
        if not parsed.hostname:
            continue
        server = "{0}://{1}:{2}".format(parsed.scheme or "http", parsed.hostname, parsed.port or 80)
        proxy = {"server": server}
        if parsed.username:
            proxy["username"] = parsed.username
            proxy["password"] = parsed.password or ""
        return proxy
    return None


def browser_login_export(profile_dir=None, timeout=300, on_status=None,
                         browser_order=("msedge", "chrome")):
    """用 Playwright 驱动系统已装 Edge/Chrome 的独立资料目录，登录后导出 cookies 项列表。

    先无头复用资料目录里的登录态（已登录则完全静默）；没有有效登录态才弹出窗口打开 B站登录页，
    等待扫码 / 账号登录，检测到有效 SESSDATA 即返回。不读取日常浏览器的 cookies 数据库。
    """
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        raise BrowserLoginError(
            "未安装 playwright：先 pip install playwright（用系统已装 Edge/Chrome，无需 playwright install）："
            + str(exc))

    profile = Path(profile_dir or DEFAULT_PROFILE_DIR)
    profile.mkdir(parents=True, exist_ok=True)

    def status(message):
        if on_status:
            on_status(message)

    proxy = _env_browser_proxy()

    def launch(pw, channel, headless):
        kwargs = {
            "user_data_dir": str(profile), "channel": channel, "headless": headless,
            "viewport": {"width": 1280, "height": 860},
            "args": ["--no-first-run", "--no-default-browser-check"],
        }
        if proxy:
            kwargs["proxy"] = proxy
        return pw.chromium.launch_persistent_context(**kwargs)

    def logged_items(ctx):
        try:
            items = cookie_items_from_playwright(ctx.cookies())
        except Exception:  # noqa: BLE001
            return None
        if not any(item["name"] == "SESSDATA" for item in items):
            return None
        return items if check_login(cookie_header(items)).get("is_login") else None

    start = time.time()
    with sync_playwright() as pw:
        # 1) 无头复用已有登录态（不弹窗）
        for channel in browser_order:
            try:
                ctx = launch(pw, channel, True)
            except Exception:  # noqa: BLE001
                continue
            try:
                items = logged_items(ctx)
            finally:
                try:
                    ctx.close()
                except Exception:  # noqa: BLE001
                    pass
            if items:
                return {"items": items, "channel": channel, "profile": str(profile),
                        "reused": True, "waited_seconds": 0.0}

        # 2) 没有有效登录态：打开窗口，等用户扫码 / 账号登录
        status("未检测到有效登录态，正在打开浏览器窗口（资料目录：{0}）…".format(profile))
        ctx = None
        channel_used = None
        last_error = None
        for channel in browser_order:
            try:
                ctx = launch(pw, channel, False)
                channel_used = channel
                break
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                ctx = None
        if ctx is None:
            raise BrowserLoginError("启动系统 Edge/Chrome 失败：{0}".format(last_error))
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                page.goto("https://passport.bilibili.com/login", wait_until="domcontentloaded", timeout=60000)
            except Exception:  # noqa: BLE001 - 页面跳转失败时用户仍可在窗口里手动打开登录页
                pass
            status("请在弹出的浏览器窗口里用 B站 App 扫码（或账号密码）登录；登录成功后脚本会自动保存 cookies 并关闭窗口。")
            deadline = time.time() + max(15, int(timeout or 300))
            while time.time() < deadline:
                try:
                    items = cookie_items_from_playwright(ctx.cookies())
                except Exception:  # noqa: BLE001 - 窗口被关闭
                    raise BrowserLoginError("浏览器窗口已被关闭，未完成登录")
                if any(item["name"] == "SESSDATA" for item in items):
                    if check_login(cookie_header(items)).get("is_login"):
                        return {"items": items, "channel": channel_used, "profile": str(profile),
                                "reused": False, "waited_seconds": round(time.time() - start, 1)}
                time.sleep(1)
            raise BrowserLoginError(
                "等待登录超时（{0} 秒）：未检测到有效 B站登录态".format(int(timeout or 300)))
        finally:
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass


def _is_bili_domain(domain):
    return "bilibili.com" in str(domain or "").lower()


def _item(name, value, domain=".bilibili.com", path="/", secure=True, expires=0, httponly=False):
    return {
        "name": str(name),
        "value": str(value),
        "domain": str(domain or ".bilibili.com"),
        "path": str(path or "/"),
        "secure": bool(secure),
        "expires": int(expires or 0),
        "httponly": bool(httponly),
    }


def _items_from_netscape(text):
    items = []
    for raw in text.splitlines():
        line = raw.strip("\r\n")
        if not line.strip():
            continue
        httponly = False
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
            httponly = True
        elif line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, _flag, path, secure, expires, name, value = parts[:7]
        if not _is_bili_domain(domain) or not name:
            continue
        items.append(_item(
            name, value, domain, path, secure.strip().upper() == "TRUE",
            expires if expires.strip().isdigit() else 0, httponly))
    return items


def _items_from_json(payload):
    if isinstance(payload, dict):
        nested = payload.get("cookies")
        if isinstance(nested, list):
            payload = nested
        elif payload and all(isinstance(v, (str, int, float)) for v in payload.values()):
            return [_item(k, v) for k, v in payload.items() if str(k).strip()]
        else:
            return []
    if not isinstance(payload, list):
        return []
    items = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        value = row.get("value")
        if not name or value is None:
            continue
        domain = str(row.get("domain") or ".bilibili.com")
        if not _is_bili_domain(domain):
            continue
        items.append(_item(
            name, value, domain, row.get("path") or "/", row.get("secure", True),
            row.get("expirationDate") or row.get("expires") or 0, row.get("httpOnly", False)))
    return items


def _items_from_header(text):
    value = (text or "").strip()
    if value.lower().startswith("cookie:"):
        value = value.split(":", 1)[1]
    items = []
    for chunk in value.replace("\r", ";").replace("\n", ";").split(";"):
        chunk = chunk.strip()
        if not chunk or "=" not in chunk:
            continue
        name, val = chunk.split("=", 1)
        name = name.strip()
        if name:
            items.append(_item(name, val.strip()))
    return items


def parse_cookies_text(text, source_name="输入"):
    """解析 cookies 文本（Netscape / JSON / Cookie 头），返回去重后的 B站 cookie 项列表。"""
    raw = (text or "").strip().lstrip("\ufeff")
    if not raw:
        raise ValueError("cookies 内容为空")
    items = []
    if raw[0] in "[{":
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None
        if payload is not None:
            items = _items_from_json(payload)
    if not items:
        items = _items_from_netscape(raw)
    if not items and "\t" not in raw:
        items = _items_from_header(raw)
    seen = set()
    unique = []
    for item in items:
        if item["name"] in seen:
            continue
        seen.add(item["name"])
        unique.append(item)
    if not unique:
        raise ValueError(
            "{0}里没有解析到 B站 cookies（支持 Netscape cookies.txt、浏览器扩展导出的 JSON、"
            "Cookie 头文本；需要包含 .bilibili.com 的 SESSDATA）".format(source_name))
    return unique


def _decode_text(raw):
    for encoding in ("utf-8-sig", "gbk"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def cookie_header(items):
    return "; ".join("{0}={1}".format(item["name"], item["value"]) for item in items if item.get("name"))


def save_netscape(path, items):
    """把 cookie 项规范化为 Netscape cookies.txt（只写 B站域），返回保存路径。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Netscape HTTP Cookie File",
        "# 由 content-digest scripts/login_check.py 规范化保存；属敏感凭据，勿提交到版本库",
    ]
    for item in items:
        domain = item.get("domain") or ".bilibili.com"
        if not _is_bili_domain(domain):
            continue
        flag = "TRUE" if domain.startswith(".") else "FALSE"
        path_value = item.get("path") or "/"
        secure = "TRUE" if item.get("secure") else "FALSE"
        expires = int(item.get("expires") or 0)
        lines.append("\t".join([
            domain, flag, path_value, secure, str(expires), item["name"], item["value"],
        ]))
    target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    try:
        os.chmod(str(target), 0o600)
    except OSError:
        pass
    return str(target)


def load_cookie_items(path=None, cookie=None, browser=None):
    """按 --cookie > --cookies 文件 > 浏览器 的顺序读取，返回 (items, source)。"""
    if cookie:
        return _items_from_header(cookie), "cookie"
    if path:
        cookie_path = Path(path)
        if not cookie_path.is_file():
            raise ValueError("cookies 文件不存在: " + str(cookie_path))
        return parse_cookies_text(_decode_text(cookie_path.read_bytes()), "cookies 文件"), "file"
    if browser:
        try:
            header = expand_links._cookie_header_from_browser(browser)
        except expand_links.BiliLinkError as exc:
            message = str(exc)
            if exc.hint:
                message += "（{0}）".format(exc.hint)
            raise ValueError(message)
        return parse_cookies_text(header, "浏览器 {0} 导出的 cookies".format(browser)), "browser:" + str(browser)
    raise ValueError("需要 --cookies / --cookie / --cookies-from-browser 之一")


def check_login(cookie_header_value):
    """调 x/web-interface/nav 校验登录态；返回结果不含任何 cookie 值。"""
    try:
        payload = expand_links._http_get_json(
            NAV_URL, headers=expand_links._base_headers(cookie_header_value))
    except expand_links.BiliLinkError as exc:
        return {"ok": False, "is_login": False, "code": exc.code, "error": str(exc), "hint": exc.hint}
    if not isinstance(payload, dict):
        return {"ok": False, "is_login": False, "error": "nav 接口返回格式异常"}
    code = payload.get("code")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    is_login = bool(data.get("isLogin"))
    result = {
        "ok": code == 0 and is_login,
        "is_login": is_login,
        "code": code,
        "message": str(payload.get("message") or ""),
        "uname": str(data.get("uname") or "") if is_login else "",
        "mid": data.get("mid") if is_login else None,
    }
    if not result["ok"]:
        result["hint"] = ("登录态无效或已过期：在浏览器重新登录 B站后重新导出 cookies"
                          if code in (0, -101) else "检查网络 / 代理后重试")
    return result


def resolve_mid(value):
    text = str(value or "").strip()
    if text.isdigit():
        return text
    container = parse_bilibili_container(text)
    if container and container.get("mid"):
        return str(container["mid"])
    raise ValueError("--test-space 需要 UP 主 mid 或空间链接（space.bilibili.com/<mid>…）: " + text)


def probe_space(mid, cookie_header_value, pages=1):
    """带（或不带）cookies 实测投稿列表接口，最多取 pages 页（默认 1 页）。"""
    warnings = []
    try:
        meta, videos = expand_links.fetch_space_videos(
            str(mid), cookie_header_value, warnings, max_pages=max(1, int(pages or 1)))
    except expand_links.BiliLinkError as exc:
        return {"ok": False, "mid": str(mid), "code": exc.code, "error": str(exc),
                "hint": exc.hint, "warnings": warnings}
    return {
        "ok": True,
        "mid": str(mid),
        "uploader": meta.get("uploader") or meta.get("name") or "",
        "total": int(meta.get("total") or 0),
        "videos_fetched": len(videos),
        "sample": [{"bvid": v.get("bvid"), "title": v.get("title"), "url": v.get("url")}
                   for v in videos[:3]],
        "warnings": warnings,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="B站 cookies 导入 / 登录态校验 / 投稿列表接口实测（输出 JSON，不含 cookie 值）")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--cookies", help="cookies 文件：Netscape cookies.txt 或浏览器扩展导出的 JSON")
    group.add_argument("--cookie", help='Cookie 头文本，如 "SESSDATA=...; bili_jct=..."')
    group.add_argument("--cookies-from-browser",
                       help="从浏览器导出（Firefox 等可解密浏览器；Chrome/Edge v20 应用绑定加密会报 DPAPI 失败，改用 --login 或扩展导出文件）")
    group.add_argument("--login", action="store_true",
                       help="自动模式：Playwright + 系统 Edge/Chrome 的独立资料目录，首次弹窗扫码登录，"
                            "之后无头复用；自动导出并保存 cookies（需 pip install playwright）")
    parser.add_argument("--test-space",
                        help="实测投稿列表接口：UP 主 mid 或空间链接（如 517327498 或 https://space.bilibili.com/517327498/video）")
    parser.add_argument("--pages", type=int, default=1,
                        help="--test-space 时最多取几页（默认 1，每页 30 条；避免多请求触发风控）")
    parser.add_argument("--compare-anonymous", action="store_true",
                        help="配合 --test-space：再用匿名请求测一次做对比")
    parser.add_argument("--save", default=str(DEFAULT_SAVE_PATH),
                        help="规范化保存 Netscape cookies 的路径（默认 <技能目录>/assets/cookies/bilibili.txt）")
    parser.add_argument("--no-save", action="store_true", help="不保存 cookies 文件")
    parser.add_argument("--login-timeout", type=int, default=300,
                        help="--login 等待扫码 / 登录的秒数（默认 300）")
    parser.add_argument("--profile", default=str(DEFAULT_PROFILE_DIR),
                        help="--login 使用的独立浏览器资料目录（默认 <技能目录>/assets/cookies/browser-profile）")
    args = parser.parse_args(argv)

    warnings = []
    browser_login_info = None
    if not (args.cookies or args.cookie or args.cookies_from_browser or args.login):
        if DEFAULT_SAVE_PATH.is_file():
            args.cookies = str(DEFAULT_SAVE_PATH)
        else:
            emit({
                "success": False,
                "error": "没有提供 cookies，且默认位置不存在 " + str(DEFAULT_SAVE_PATH),
                "hint": "用浏览器扩展导出 cookies.txt（Netscape 格式，需含 .bilibili.com）后："
                        "--cookies <文件路径>，或直接放到默认位置再运行本脚本；"
                        "自动模式用 --login（首次扫码登录一次，之后免扫码复用）；"
                        "也支持 --cookie \"SESSDATA=...; bili_jct=...\" 或 --cookies-from-browser firefox",
            })
            return 1

    if args.login:
        def on_status(message):
            print("[login] " + message, file=sys.stderr)

        try:
            result = browser_login_export(
                profile_dir=args.profile, timeout=args.login_timeout, on_status=on_status)
        except BrowserLoginError as exc:
            emit({"success": False, "error": str(exc)})
            return 1
        items = result["items"]
        source = "browser-login:" + str(result["channel"])
        browser_login_info = {
            "channel": result["channel"],
            "profile": result["profile"],
            "reused": bool(result["reused"]),
            "waited_seconds": result["waited_seconds"],
        }
    else:
        try:
            items, source = load_cookie_items(
                path=args.cookies, cookie=args.cookie, browser=args.cookies_from_browser)
        except ValueError as exc:
            emit({"success": False, "error": str(exc)})
            return 1

    header = cookie_header(items)
    names = sorted({item["name"] for item in items})
    summary = {
        "cookie_source": source,
        "cookie_names": names,
        "has_sessdata": "SESSDATA" in names,
        "has_bili_jct": "bili_jct" in names,
        "has_dedeuserid": "DedeUserID" in names,
        "saved_to": None,
        "login": check_login(header),
        "warnings": warnings,
    }
    if browser_login_info is not None:
        summary["browser_login"] = browser_login_info
    if not summary["has_sessdata"]:
        warnings.append("cookies 里没有 SESSDATA：通常不是登录态，投稿列表接口仍可能被风控")

    if not args.no_save:
        save_path = Path(args.save)
        source_path = Path(args.cookies).resolve() if args.cookies else None
        if source_path and save_path.resolve() == source_path:
            summary["saved_to"] = str(save_path)
        else:
            try:
                summary["saved_to"] = save_netscape(str(save_path), items)
            except OSError as exc:
                warnings.append("保存 cookies 文件失败：{0}".format(exc))

    if args.test_space:
        try:
            mid = resolve_mid(args.test_space)
        except ValueError as exc:
            emit({"success": False, "error": str(exc)})
            return 1
        if summary["login"].get("is_login"):
            summary["space_probe"] = probe_space(mid, header, args.pages)
        else:
            summary["space_probe"] = {
                "ok": False, "mid": mid, "skipped": True,
                "error": "登录态无效，未测试投稿列表接口",
            }
        if args.compare_anonymous:
            summary["anonymous_probe"] = probe_space(mid, "", args.pages)

    success = bool(summary["login"].get("ok")) and (
        not args.test_space or bool(summary.get("space_probe", {}).get("ok")))
    payload = {"success": success}
    payload.update(summary)
    emit(payload)
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
