#!/usr/bin/env python3
"""批量准备素材：并发抓取一组 B站视频的字幕 / 音频，提取字幕文本并判定是否需要转写。

输入（二选一）：
  --links FILE   expand_links.py 输出的 JSON（也可用 - 从 stdin 读）
  --url URL      B站 UP 主 / 合集 / 系列链接（先调用 expand_links 展开）

对每个视频使用独立目录 <work-root>/<bvid>/，用线程池并发（默认 3 线程，只做网络/IO 与本地解析）：
  1. subs 模式下载：拿到 info.json 与字幕；
  2. 有字幕 → 提取为 transcript.txt（带时间戳），按字符数/覆盖率给出 verdict；
  3. 没有字幕或 verdict != ok → 下载音频（--skip-audio 可关闭），供批量转写。

输出 JSON：
  videos[]           每条含 work_dir / uploader / upload_date / verdict / char_count / coverage /
                     transcript / transcribe_output / subtitle_files / audio_files / needs_transcription /
                     info_json / error（音频下载失败时另有 audio_error）
  transcribe_jobs[]  需要转写且音频已就绪的 {bvid, input_dir, output}，可直接拼成 run_local.py 的
                     --input-dir / --output 成对参数，一次批量转写（共享模型，GPU 上限 3 线程）

为什么下载能并行、转写不能：下载是网络 IO 密集（yt-dlp 子进程，各视频独立目录）；
转写是 GPU 密集，由 run_local.py 一次批量调用，多线程共享同一个已加载模型（最多 3 线程）。
"""

import argparse
import json
import locale
import os
import re
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import download  # noqa: E402
import expand_links  # noqa: E402
import extract_subtitles  # noqa: E402
from utils import detect_video_platform, emit, find_subtitle_files, get_video_info  # noqa: E402

DEFAULT_WORKERS = 3
MAX_WORKERS = 8
DEFAULT_WORK_ROOT = ".content-digest"

VIDEO_FIELDS = (
    "index", "bvid", "title", "url", "duration", "pubdate_text",
    "work_dir", "uploader", "upload_date", "verdict", "char_count", "coverage",
    "needs_transcription", "transcript", "transcribe_output",
    "subtitle_files", "audio_files", "info_json", "error",
)


def clamp_workers(workers, total):
    """并发上限：默认 3，限制在 1..min(8, 视频数)。"""
    try:
        value = int(workers or DEFAULT_WORKERS)
    except (TypeError, ValueError):
        value = DEFAULT_WORKERS
    return max(1, min(value, MAX_WORKERS, max(1, int(total or 0))))


def _decode_json_bytes(raw):
    """按 UTF-8 解码；失败时退回系统本地编码 / GBK（Windows 下 Python 管道与重定向按代码页编码）。"""
    encodings = ["utf-8-sig"]
    for candidate in (locale.getpreferredencoding(False), "gbk"):
        if candidate and candidate.lower().replace("-", "") not in [e.lower().replace("-", "") for e in encodings]:
            encodings.append(candidate)
    for encoding in encodings:
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def load_links(path):
    """读取 expand_links.py 输出的 JSON（文件路径，或 '-' 表示 stdin），返回 (videos, source)。"""
    if path == "-":
        try:
            payload = json.loads(_decode_json_bytes(sys.stdin.buffer.read()))
        except ValueError as exc:
            raise ValueError("stdin 不是有效 JSON：{0}".format(exc))
    else:
        try:
            raw = Path(path).read_bytes()
        except OSError as exc:
            raise ValueError("读取 links 文件失败：{0}".format(exc))
        try:
            payload = json.loads(_decode_json_bytes(raw))
        except ValueError as exc:
            raise ValueError("links 文件不是有效 JSON：{0}".format(exc))

    if isinstance(payload, list):
        videos, source = payload, None
    elif isinstance(payload, dict):
        if payload.get("success") is False:
            raise ValueError("expand_links 输出为失败：{0}".format(payload.get("error") or "未知错误"))
        videos = payload.get("videos") or []
        source = payload.get("source")
    else:
        videos, source = [], None
    if not videos:
        raise ValueError("links 里没有 videos[]（应为 expand_links.py 的 JSON 输出）")
    return videos, source


def _id_from_url(url):
    """从 B站视频链接取 bvid（或 av 号），取不到返回空串。"""
    if detect_video_platform(url) != "bilibili":
        return ""
    match = re.search(r"(BV[0-9A-Za-z]+)", url)
    if match:
        return match.group(1)
    match = re.search(r"/video/av(\d+)", url, re.IGNORECASE)
    if match:
        return "av" + match.group(1)
    return ""


def normalize_videos(videos, warnings=None):
    """把 expand_links 的 videos[]（或字符串 URL 列表）整理成统一的目标列表，按 bvid 去重。"""
    warnings = warnings if warnings is not None else []
    targets = []
    seen = set()
    for item in videos or []:
        if isinstance(item, str):
            item = {"url": item}
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        bvid = str(item.get("bvid") or "").strip()
        if not url and bvid:
            url = "https://www.bilibili.com/video/" + bvid
        if not url:
            continue
        if not bvid:
            bvid = _id_from_url(url)
        if not bvid or detect_video_platform(url) != "bilibili":
            warnings.append("跳过非 B站视频链接：{0}".format(url))
            continue
        if bvid in seen:
            warnings.append("跳过重复视频：{0}".format(bvid))
            continue
        seen.add(bvid)
        targets.append({
            "index": len(targets) + 1,
            "bvid": bvid,
            "title": str(item.get("title") or ""),
            "url": url,
            "duration": item.get("duration"),
            "pubdate_text": str(item.get("pubdate_text") or ""),
            "from": item.get("from"),
        })
    return targets


def _download_isolated(url, output_dir, mode, download_kwargs):
    """调用 download.download；传了 cookies 文件时每个任务用临时副本。

    yt-dlp 退出时会把 cookie jar 写回 --cookies 指向的文件，多进程并发共用同一文件会互相覆盖。
    """
    kwargs = dict(download_kwargs or {})
    temp_cookie = None
    cookies_file = kwargs.get("cookies_file")
    if cookies_file:
        try:
            fd, temp_cookie = tempfile.mkstemp(prefix="content-digest_ck_", suffix=".txt")
            os.close(fd)
            shutil.copyfile(cookies_file, temp_cookie)
            kwargs["cookies_file"] = temp_cookie
        except OSError:
            # 源文件不存在等情况交给 download.download 报错；清理可能已创建的临时文件
            if temp_cookie:
                try:
                    os.unlink(temp_cookie)
                except OSError:
                    pass
            temp_cookie = None
    try:
        return download.download(url, output_dir, mode=mode, **kwargs)
    finally:
        if temp_cookie:
            try:
                os.unlink(temp_cookie)
            except OSError:
                pass


def _prepare_one(target, work_root, download_kwargs):
    """阶段 1：抓字幕 + 提取文本 + 判 verdict。"""
    bvid = target["bvid"]
    work_dir = Path(work_root) / bvid
    transcript_path = work_dir / "transcript.txt"
    entry = dict(target)
    entry.update({
        "work_dir": str(work_dir),
        "uploader": "",
        "upload_date": "",
        "verdict": None,
        "char_count": None,
        "coverage": None,
        "needs_transcription": True,
        "transcript": None,
        "transcribe_output": str(transcript_path),
        "subtitle_files": [],
        "audio_files": [],
        "info_json": None,
        "error": None,
        "audio_error": None,
    })

    payload = _download_isolated(target["url"], str(work_dir), "subs", download_kwargs)
    entry["info_json"] = payload.get("info_json")
    entry["subtitle_files"] = [str(p) for p in (payload.get("subtitle_files") or [])]

    info = get_video_info(str(work_dir))
    if info:
        entry["uploader"] = str(info.get("uploader") or "")
        entry["upload_date"] = str(info.get("upload_date") or "")
        if not entry.get("title"):
            entry["title"] = str(info.get("title") or "")
        if not entry.get("duration") and info.get("duration"):
            entry["duration"] = info.get("duration")

    subtitle_files = find_subtitle_files(str(work_dir))
    if not entry["subtitle_files"] and subtitle_files:
        entry["subtitle_files"] = [str(p) for p in subtitle_files]

    if info is None and not payload.get("success"):
        # yt-dlp 完全失败（连 info.json 都没拿到）：记录错误，不再浪费时间试音频
        entry["verdict"] = "insufficient: 抓取失败"
        entry["error"] = str(payload.get("error") or "字幕抓取失败")
        return entry

    if entry["subtitle_files"]:
        result = extract_subtitles.extract(str(work_dir), str(transcript_path), timestamps=True)
        if result.get("success"):
            entry["transcript"] = str(transcript_path)
            entry["char_count"] = result.get("char_count")
            entry["coverage"] = result.get("coverage")
            entry["verdict"] = result.get("verdict")
            entry["needs_transcription"] = result.get("verdict") != "ok"
        else:
            entry["verdict"] = "insufficient: " + str(result.get("error") or "字幕解析失败")
    else:
        entry["verdict"] = "insufficient: 无字幕"
    return entry


def _fetch_audio(entry, download_kwargs):
    """阶段 2：给需要转写的视频下载音频（复用 entry 上的 work_dir / url）。"""
    payload = _download_isolated(entry["url"], entry["work_dir"], "audio", download_kwargs)
    entry["audio_files"] = [str(p) for p in (payload.get("audio_files") or [])]
    if payload.get("success") and entry["audio_files"]:
        entry["audio_error"] = None
    else:
        entry["audio_error"] = str(payload.get("error") or "音频下载失败")
        entry["error"] = entry.get("error") or entry["audio_error"]
    return entry


def prepare_batch(targets, work_root=DEFAULT_WORK_ROOT, workers=DEFAULT_WORKERS,
                  skip_audio=False, download_kwargs=None, on_progress=None):
    """并发准备一批视频的素材；返回与 targets 顺序一致的 entries。"""
    download_kwargs = download_kwargs or {}
    total = len(targets)
    if not total:
        return []
    workers = clamp_workers(workers, total)

    def _subs(target):
        entry = _prepare_one(target, work_root, download_kwargs)
        if on_progress:
            on_progress(entry)
        return entry

    with ThreadPoolExecutor(max_workers=workers) as pool:
        entries = list(pool.map(_subs, targets))

    need_audio = [index for index, entry in enumerate(entries)
                  if entry["needs_transcription"] and not entry.get("error")]
    if need_audio and not skip_audio:
        def _audio(index):
            entry = _fetch_audio(entries[index], download_kwargs)
            if on_progress:
                on_progress(entry)
            return index, entry

        with ThreadPoolExecutor(max_workers=workers) as pool:
            for index, entry in pool.map(_audio, need_audio):
                entries[index] = entry

    return entries


def summarize(entries, work_root, workers=DEFAULT_WORKERS, skip_audio=False,
              source=None, warnings=None):
    """汇总为对外的 JSON payload。"""
    warnings = list(warnings or [])
    videos = []
    transcribe_jobs = []
    ready_count = 0
    failed_count = 0
    need_count = 0
    for entry in entries:
        item = {key: entry.get(key) for key in VIDEO_FIELDS}
        if entry.get("from"):
            item["from"] = entry["from"]
        if entry.get("audio_error"):
            item["audio_error"] = entry["audio_error"]
        videos.append(item)
        if entry.get("error"):
            failed_count += 1
            continue
        if entry.get("needs_transcription"):
            need_count += 1
            if entry.get("audio_files"):
                transcribe_jobs.append({
                    "bvid": entry["bvid"],
                    "input_dir": entry["work_dir"],
                    "output": entry["transcribe_output"],
                })
        else:
            ready_count += 1

    usable = ready_count + (need_count if skip_audio else len(transcribe_jobs))
    payload = {
        "success": usable > 0,
        "work_root": str(work_root),
        "workers": clamp_workers(workers, len(entries)),
        "skip_audio": bool(skip_audio),
        "count": len(videos),
        "ready": ready_count,
        "need_transcription": need_count,
        "audio_ready": len(transcribe_jobs),
        "failed": failed_count,
        "videos": videos,
        "transcribe_jobs": transcribe_jobs,
        "warnings": warnings,
    }
    if source is not None:
        payload["source"] = source
    if usable == 0:
        payload["error"] = "所有视频都准备失败（字幕抓取 / 音频下载均未成功）"
        payload["hint"] = ("查看 videos[].error；常见原因：网络 / 代理、需要登录 cookies、"
                           "yt-dlp 版本过旧，或该列表里没有可下载的视频")
    return payload


def main():
    parser = argparse.ArgumentParser(
        description="批量并发准备 B站视频素材：抓字幕 → 提取文本 → 字幕不足时下载音频（供批量转写）")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--links", help="expand_links.py 输出的 JSON 文件（- 表示从 stdin 读）")
    group.add_argument("--url", help="B站 UP 主 / 合集 / 系列链接（先调用 expand_links 展开）")
    parser.add_argument("--work-root", default=DEFAULT_WORK_ROOT,
                        help="工作目录根，每个视频用 <work-root>/<bvid>/（默认 .content-digest）")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS,
                        help="并发线程数，只用于下载与本地提取（默认 3，上限 8；转写另由 run_local.py 并发，GPU 上限 3）")
    parser.add_argument("--skip-audio", action="store_true",
                        help="只抓字幕并给出 verdict，不下载需要转写的音频")
    parser.add_argument("--order", choices=["asc", "desc"], default="asc",
                        help="配合 --url：展开后的排序（默认 asc 旧→新）")
    parser.add_argument("--limit", type=int, default=0,
                        help="配合 --url：只处理排序后的前 N 个视频")
    parser.add_argument("--sub-langs", help="覆盖 B站默认字幕语言规则，如 'zh.*,en'")
    parser.add_argument("--cookies", help="cookies.txt 文件路径（Netscape 格式）")
    parser.add_argument("--cookie", help='直接给 Cookie 头，如 "SESSDATA=...; bili_jct=..."（仅用于 --url 展开聚合链接）')
    parser.add_argument("--cookies-from-browser",
                        help="从浏览器读取 cookies：chrome/edge/firefox/brave...（展开与下载共用）")
    args = parser.parse_args()

    if args.cookies and not Path(args.cookies).is_file():
        emit({"success": False, "error": "cookies 文件不存在: " + str(args.cookies)})
        sys.exit(1)

    warnings = []
    source = None
    if args.url:
        try:
            cookie_header = expand_links.resolve_cookie_header(
                cookie=args.cookie, cookies_file=args.cookies,
                cookies_from_browser=args.cookies_from_browser)
        except expand_links.BiliLinkError as exc:
            warnings.append("解析 cookies 失败，按未登录展开：{0}".format(exc))
            cookie_header = ""
        expanded = expand_links.expand_bilibili_link(
            args.url, order=args.order, limit=max(0, args.limit or 0),
            cookie_header=cookie_header, warnings=[])
        if not expanded.get("success"):
            emit({"success": False, "error": expanded.get("error") or "展开失败",
                  "hint": expanded.get("hint") or "", "source": expanded.get("source")})
            sys.exit(1)
        raw_videos = expanded.get("videos") or []
        source = expanded.get("source")
        warnings.extend(expanded.get("warnings") or [])
    else:
        try:
            raw_videos, source = load_links(args.links)
        except ValueError as exc:
            emit({"success": False, "error": str(exc)})
            sys.exit(1)

    targets = normalize_videos(raw_videos, warnings)
    if not targets:
        emit({"success": False, "error": "没有可处理的视频（videos 为空或格式不对）"})
        sys.exit(1)

    download_kwargs = {
        "sub_langs": args.sub_langs,
        "cookies_file": args.cookies,
        "cookies_from_browser": args.cookies_from_browser,
    }

    def on_progress(entry):
        status = ("error: " + str(entry.get("error"))) if entry.get("error") else str(entry.get("verdict") or "")
        print("[prepare] {0} {1}".format(entry["bvid"], status), file=sys.stderr)

    entries = prepare_batch(
        targets, work_root=args.work_root, workers=args.workers,
        skip_audio=args.skip_audio, download_kwargs=download_kwargs,
        on_progress=on_progress)
    payload = summarize(
        entries, args.work_root, workers=clamp_workers(args.workers, len(targets)),
        skip_audio=args.skip_audio, source=source, warnings=warnings)
    emit(payload)
    sys.exit(0 if payload.get("success") else 1)


if __name__ == "__main__":
    main()
