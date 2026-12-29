#!/usr/bin/env python3
"""从 SRT / VTT / B站 JSON 字幕提取带时间戳的纯文本，并报告字幕覆盖率。"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import emit, find_subtitle_files, get_video_info  # noqa: E402


def _parse_clock(value: str):
    """'00:01:23,456' / '01:23.456' / '83.4' → 秒。解析失败返回 None。"""
    if not value:
        return None
    value = value.strip().replace(",", ".")
    parts = value.split(":")
    try:
        numbers = [float(p) for p in parts]
    except ValueError:
        return None
    total = 0.0
    for number in numbers:
        total = total * 60 + number
    return total


def _label(seconds) -> str:
    total = int(round(float(seconds or 0)))
    return "{h:02d}:{m:02d}:{s:02d}".format(
        h=total // 3600, m=total % 3600 // 60, s=total % 60)


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text)          # HTML 标签
    text = re.sub(r"\{[^}]*\}", "", text)         # ASS/VTT 样式标记
    text = text.replace("&nbsp;", " ").replace("&amp;", "&")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def parse_blocks(content: str, timestamps: bool = False):
    """SRT 与 VTT 的通用解析：按空行分块，找含 '-->' 的时间行。"""
    content = re.sub(r"^\ufeff?WEBVTT.*?(\n\n|$)", "", content, flags=re.DOTALL)
    content = re.sub(r"^NOTE\b.*?(\n\n|$)", "", content, flags=re.DOTALL | re.MULTILINE)

    lines, last_seconds = [], None
    for block in re.split(r"\n\s*\n", content.strip()):
        block_lines = block.splitlines()
        timing_index = next((i for i, line in enumerate(block_lines) if "-->" in line), None)
        if timing_index is None:
            continue

        start_raw, _, rest = block_lines[timing_index].partition("-->")
        end_raw = rest.strip().split(" ")[0] if rest.strip() else ""
        end_seconds = _parse_clock(end_raw)
        start_seconds = _parse_clock(start_raw.strip().split(" ")[0])
        if end_seconds is not None:
            last_seconds = max(last_seconds or 0.0, end_seconds)

        text = _clean(" ".join(block_lines[timing_index + 1:]))
        if text:
            prefix = "[{0}] ".format(_label(start_seconds or 0)) if timestamps else ""
            lines.append(prefix + text)
    return lines, last_seconds


def parse_json_subtitle(content: str, timestamps: bool = False):
    """B站 JSON 字幕（body/subtitles 数组，含 from/to）。"""
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return [], None

    def walk(items):
        out, last = [], None
        for item in items:
            if isinstance(item, str):
                text = _clean(item)
                if text:
                    out.append(text)
                continue
            if not isinstance(item, dict):
                continue
            text = _clean(str(item.get("content") or item.get("text") or ""))
            if not text:
                continue
            start = item.get("from")
            end = item.get("to")
            try:
                end_seconds = float(end) if end is not None else None
            except (TypeError, ValueError):
                end_seconds = None
            if end_seconds is not None:
                last = max(last or 0.0, end_seconds)
            prefix = ""
            if timestamps and start is not None:
                try:
                    prefix = "[{0}] ".format(_label(float(start)))
                except (TypeError, ValueError):
                    prefix = ""
            out.append(prefix + text)
        return out, last

    if isinstance(data, dict):
        for key in ("body", "subtitles", "lines"):
            if isinstance(data.get(key), list):
                return walk(data[key])
    if isinstance(data, list):
        return walk(data)
    return [], None


def select_subtitle(files: list, preferred: str = None):
    """挑字幕：显式指定 > 中文 > 英文 > 第一个。"""
    if preferred:
        for f in files:
            if preferred.lower() in f.name.lower():
                return f

    def score(path: Path) -> tuple:
        name = path.name.lower()
        rank = 3
        if any(tag in name for tag in ("zh", "chinese", "chs", "cht", "中文")):
            rank = 0
        elif "en" in name:
            rank = 1
        # 同语种优先 srt，其次 vtt
        fmt = 0 if path.suffix.lower() == ".srt" else 1
        return (rank, fmt, len(path.name))

    return sorted(files, key=score)[0]


def extract(input_dir: str, output_path: str, timestamps: bool = False,
            preferred: str = None):
    subtitle_files = find_subtitle_files(input_dir)
    if not subtitle_files:
        return {
            "success": False,
            "error": "未找到字幕文件，请改用转录（transcribe.py）",
            "input_dir": str(input_dir),
        }

    selected = select_subtitle(subtitle_files, preferred)
    suffix = selected.suffix.lower()
    if suffix == ".ass" or suffix == ".ssa":
        return {
            "success": False,
            "error": "不支持 .ass 字幕，请安装 ffmpeg 后重跑 download.py（会转成 srt）",
            "input": str(selected),
        }

    content = selected.read_text(encoding="utf-8", errors="ignore")
    if suffix == ".json":
        lines, last_seconds = parse_json_subtitle(content, timestamps)
    else:
        lines, last_seconds = parse_blocks(content, timestamps)

    text = "\n".join(lines).strip()
    if not text:
        return {"success": False, "error": "字幕文件为空或解析失败", "input": str(selected)}

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")

    info = get_video_info(input_dir)
    duration = (info or {}).get("duration")
    coverage = None
    if duration and last_seconds:
        try:
            coverage = round(min(last_seconds / float(duration), 1.0), 3)
        except (TypeError, ValueError, ZeroDivisionError):
            coverage = None

    return {
        "success": True,
        "input": str(selected),
        "output": str(output),
        "char_count": len(text),
        "line_count": len(lines),
        "duration_seconds": duration,
        "subtitle_end_seconds": round(last_seconds, 1) if last_seconds else None,
        "coverage": coverage,
        "candidates": [str(f) for f in subtitle_files],
        "verdict": _verdict(len(text), coverage),
    }


def _verdict(char_count: int, coverage):
    """给出"字幕够不够用"的粗判，供模型决策是否补转写。"""
    if char_count < 300:
        return "insufficient: 文本过短"
    if coverage is not None and coverage < 0.6:
        return "insufficient: 覆盖率 {0:.0%}".format(coverage)
    return "ok"


def main():
    parser = argparse.ArgumentParser(description="从字幕文件提取纯文本")
    parser.add_argument("--input-dir", required=True, help="包含字幕文件的目录")
    parser.add_argument("--output", required=True, help="输出文本文件路径")
    parser.add_argument("--timestamps", action="store_true", help="保留 [HH:MM:SS] 时间戳")
    parser.add_argument("--prefer", help="优先匹配的字幕文件名片段，如 zh-Hans")

    args = parser.parse_args()
    result = extract(args.input_dir, args.output, args.timestamps, args.prefer)
    emit(result)
    sys.exit(0 if result.get("success") else 1)


if __name__ == "__main__":
    main()
