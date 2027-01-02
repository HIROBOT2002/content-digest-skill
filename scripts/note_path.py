#!/usr/bin/env python3
"""计算知识库笔记的保存路径：<当前目录>/<UP 主或作者>/<yyyymmdd>-<标题简述>.md。

只做三件事：清洗目录/文件名、确定日期、检查同名冲突；不写文件内容。
用法：
    python scripts/note_path.py --info-json "$WORK/BV1xx411c7BF_p1.info.json" --base-dir .
    python scripts/note_path.py --author "少数派" --title "xxx" --upload-date 20261229
"""

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import emit  # noqa: E402

MAX_AUTHOR_LEN = 40  # 仅限制作者目录名长度；标题简述保留完整标题，不做截断


def _clean_segment(text: str, max_len=None) -> str:
    """把任意文本清洗成可做目录/文件名的片段：只留字母数字（含中文）、下划线、连字符；max_len 为空则不截断。"""
    text = text or ""
    # 去掉小红书/B站常见的话题标签外壳：#话题#、#话题[话题]#、[话题]
    text = re.sub(r"#[^#\n]{1,40}?(?:\[话题\])?#", " ", text)
    text = text.replace("[话题]", " ")
    text = re.sub(r"\s+", "-", text.strip())
    text = re.sub(r"[^\w-]", "-", text, flags=re.UNICODE)
    text = re.sub(r"[-_]{2,}", "-", text).strip("-_.")
    if max_len:
        text = text[:max_len].rstrip("-_.")
    return text


def sanitize_author(name: str) -> str:
    return _clean_segment(name, MAX_AUTHOR_LEN) or "未知作者"


def sanitize_title(title: str) -> str:
    return _clean_segment(title) or "未命名"


def _valid_date(text: str) -> str:
    text = (text or "").strip()
    if re.fullmatch(r"\d{8}", text):
        try:
            datetime.datetime.strptime(text, "%Y%m%d")
            return text
        except ValueError:
            return ""
    return ""


def _read_info(info_json) -> dict:
    if isinstance(info_json, dict):
        return info_json
    if info_json:
        path = Path(info_json)
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return {}
    return {}


def resolve_note_path(base_dir=".", info=None, info_json=None, author=None, title=None,
                      upload_date=None, today=None):
    """返回笔记的目标路径与命名信息（不创建任何文件）。"""
    info = _read_info(info_json) if info is None else (info if isinstance(info, dict) else {})
    raw_author = author or info.get("uploader") or info.get("channel") or ""
    raw_title = title or info.get("title") or ""
    author_clean = sanitize_author(raw_author)
    title_clean = sanitize_title(raw_title)

    date_value = _valid_date(upload_date or "") or _valid_date(str(info.get("upload_date") or ""))
    if date_value:
        date_source = "publish"
    else:
        today_value = today or datetime.date.today()
        date_value = today_value.strftime("%Y%m%d") if isinstance(today_value, (datetime.date, datetime.datetime)) \
            else str(today_value)
        date_source = "digest"

    directory = Path(base_dir) / author_clean
    filename = "{0}-{1}.md".format(date_value, title_clean)
    target = directory / filename
    alternative = None
    if target.exists():
        for index in range(2, 100):
            candidate = directory / "{0}-{1}-{2}.md".format(date_value, title_clean, index)
            if not candidate.exists():
                alternative = candidate
                break

    return {
        "success": True,
        "author": raw_author or author_clean,
        "author_dir": author_clean,
        "title": raw_title or title_clean,
        "title_slug": title_clean,
        "date": date_value,
        "date_source": date_source,
        "directory": str(directory),
        "filename": filename,
        "path": str(target),
        "collision": target.exists(),
        "alternative_path": str(alternative) if alternative else None,
    }


def main():
    parser = argparse.ArgumentParser(description="计算知识库笔记保存路径（<作者>/<yyyymmdd>-<标题>.md）")
    parser.add_argument("--info-json", help="info.json 路径（从 uploader/title/upload_date 取名）")
    parser.add_argument("--base-dir", default=".", help="笔记根目录，默认当前目录")
    parser.add_argument("--author", help="覆盖作者/UP 主名称")
    parser.add_argument("--title", help="覆盖标题")
    parser.add_argument("--upload-date", help="覆盖发布日期，格式 yyyymmdd")
    parser.add_argument("--today", help="覆盖整理日期（测试用），格式 yyyymmdd")
    parser.add_argument("--create-dir", action="store_true", help="顺便创建作者目录")
    args = parser.parse_args()

    today = args.today
    if today:
        try:
            today = datetime.datetime.strptime(today, "%Y%m%d").date()
        except ValueError:
            parser.error("--today 需为 yyyymmdd")

    result = resolve_note_path(
        base_dir=args.base_dir,
        info_json=args.info_json,
        author=args.author,
        title=args.title,
        upload_date=args.upload_date,
        today=today,
    )
    if args.create_dir:
        Path(result["directory"]).mkdir(parents=True, exist_ok=True)
    emit(result)
    sys.exit(0)


if __name__ == "__main__":
    main()
