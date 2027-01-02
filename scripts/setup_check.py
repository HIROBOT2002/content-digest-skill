#!/usr/bin/env python3
"""依赖检查：区分"缺了做不了"与"缺了少一条能力"。"""

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import (  # noqa: E402
    config_info,
    ensure_ffmpeg_on_path,
    load_config_file,
    loaded_config_file,
)

ensure_ffmpeg_on_path()


def check_command(name: str, version_flag: str = "--version"):
    path = shutil.which(name)
    if not path:
        return {"installed": False, "command": name}
    try:
        result = subprocess.run([name, version_flag], capture_output=True,
                                text=True, timeout=30)
        output = (result.stdout or result.stderr or "").strip()
        version = output.splitlines()[0][:120] if output else "unknown"
    except (subprocess.SubprocessError, OSError):
        version = "unknown"
    return {"installed": True, "command": name, "path": path, "version": version}


def check_module(module: str):
    try:
        __import__(module)
        return True
    except ImportError:
        return False


def detect_pdf_backend():
    """笔记聚合 PDF 文本抽取后端：pdftotext 或 Python 模块；没有返回空串。"""
    if shutil.which("pdftotext"):
        return "pdftotext"
    for module in ("pypdf", "PyPDF2", "fitz", "pdfplumber", "pdfminer"):
        if check_module(module):
            return module
    return ""


def probe_faster_whisper(python_exe: str) -> str:
    """返回该解释器的 faster-whisper 版本号；不能 import 时返回空串。"""
    code = ("import faster_whisper, importlib.metadata as m; "
            "print(m.version('faster-whisper'))")
    try:
        result = subprocess.run([python_exe, "-c", code],
                                capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=30)
        if result.returncode == 0 and (result.stdout or "").strip():
            return (result.stdout or "").strip().splitlines()[-1].strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


def current_faster_whisper_version() -> str:
    """当前解释器里 faster-whisper 的版本号；取不到返回空串。"""
    try:
        import importlib.metadata as metadata
        return metadata.version("faster-whisper")
    except Exception:  # noqa: BLE001
        try:
            import faster_whisper
            return str(getattr(faster_whisper, "__version__", "") or "")
        except Exception:  # noqa: BLE001
            return ""


def find_local_whisper_python():
    """找装有 faster-whisper 的解释器（探测顺序与 scripts/run_local.py 一致），返回 (python, version)。"""
    candidates = []

    def add(path):
        if path and path not in candidates:
            candidates.append(path)

    add(os.environ.get("CONTENT_DIGEST_PYTHON"))
    add(sys.executable)
    for name in ("python3", "python"):
        add(shutil.which(name))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            version = probe_faster_whisper(candidate)
            if version:
                return candidate, version
    return None, ""


def install_hint(key: str) -> str:
    """与平台无关的安装提示（具体用哪种包管理器由使用方决定）。"""
    if key == "yt-dlp":
        return "pip install -U yt-dlp  （或用系统包管理器安装）"
    if key in ("ffmpeg", "ffprobe"):
        return "安装 ffmpeg/ffprobe 并加入 PATH，或设置 CONTENT_DIGEST_FFMPEG_DIR 指向其所在目录"
    if key == "faster_whisper":
        return ("在独立 venv 中执行 pip install -r requirements-whisper.txt（固定 faster-whisper==1.2.1），"
                "并在 config.env 中设置 CONTENT_DIGEST_PYTHON")
    if key == "whisper":
        return "pip install openai-whisper  （需系统 ffmpeg，包体较大）"
    if key == "notes_pdf":
        return "安装 poppler 的 pdftotext，或 pip install pypdf（仅笔记聚合的 PDF 需要）"
    return ""


def main():
    system = platform.system()
    yt_dlp = check_command("yt-dlp", "--version")
    ffmpeg = check_command("ffmpeg", "-version")
    ffprobe = check_command("ffprobe", "-version")
    pdf_backend = detect_pdf_backend()

    load_config_file()
    config_file = loaded_config_file()
    modules = {name: check_module(name)
               for name in ("faster_whisper", "whisper")}
    venv_python, venv_version = None, ""
    faster_whisper_version = ""
    if modules["faster_whisper"]:
        faster_whisper_version = current_faster_whisper_version()
    elif not modules["whisper"]:
        venv_python, venv_version = find_local_whisper_python()
        faster_whisper_version = venv_version

    missing_required, degraded, hints = [], [], []

    print("=== content-digest 依赖检查 ===")
    print("系统: {0} / Python {1}".format(system, platform.python_version()))
    if config_file:
        print("配置文件: {0}".format(config_file))
    print()

    if yt_dlp["installed"]:
        print("[OK]      yt-dlp    " + str(yt_dlp.get("version")))
    else:
        print("[REQUIRED] yt-dlp    未安装 —— 无法下载字幕/音频/视频")
        missing_required.append("yt-dlp")
        hints.append(install_hint("yt-dlp"))

    if ffmpeg["installed"]:
        print("[OK]      ffmpeg    " + str(ffmpeg.get("version"))[:80])
    else:
        print("[DEGRADED] ffmpeg   未安装 —— 不能抽音频转写、不能抽帧、字幕保留 vtt")
        degraded.append("ffmpeg")
        hints.append(install_hint("ffmpeg"))

    if not ffprobe["installed"]:
        degraded.append("ffprobe")
    if not ffmpeg["installed"]:
        print("[DEGRADED] ffprobe  随 ffmpeg 一起安装")

    print()
    if modules["faster_whisper"]:
        print("[OK]      faster-whisper {0}  本地转写可用".format(faster_whisper_version or ""))
    elif modules["whisper"]:
        print("[OK]      openai-whisper  本地转写可用（需 ffmpeg）")
    elif venv_python:
        print("[OK]      本地转写   faster-whisper {0} 可用（经 run_local.py，{1}）".format(
            venv_version or "?", venv_python))
    else:
        print("[DEGRADED] 本地转写  未安装 faster-whisper / openai-whisper")
        degraded.append("local_whisper")
        hints.append(install_hint("faster_whisper"))

    print()
    if pdf_backend:
        print("[OK]      笔记聚合 PDF 文本抽取  " + pdf_backend)
    else:
        print("[DEGRADED] 笔记聚合 PDF 文本抽取  未找到 pdftotext 或 pypdf / PyMuPDF / pdfplumber / pdfminer（md / txt / html / docx 不受影响）")
        degraded.append("notes_pdf")
        hints.append(install_hint("notes_pdf"))

    print()
    print("转写仅支持本地模型（faster-whisper / openai-whisper），不使用在线 API。")

    payload = {
        "ok": not missing_required,
        "system": system,
        "python": platform.python_version(),
        "commands": {"yt-dlp": yt_dlp, "ffmpeg": ffmpeg, "ffprobe": ffprobe},
        "python_modules": modules,
        "config_file": config_file,
        "config": config_info(),
        "local_whisper_python": venv_python,
        "local_whisper_version": faster_whisper_version or None,
        "missing_required": missing_required,
        "degraded": sorted(set(degraded)),
        "capabilities": {
            "subtitles": bool(yt_dlp["installed"]),
            "bilibili_note": True,
            "xiaohongshu_note": True,
            "xiaohongshu_video": True,
            "xueqiu_note": True,
            "bilibili_links": True,
            "audio_transcribe_local": bool(
                yt_dlp["installed"] and (modules["faster_whisper"] or modules["whisper"] or venv_python)),
            "srt_conversion": bool(ffmpeg["installed"]),
            "frame_extraction": bool(ffmpeg["installed"] and ffprobe["installed"]),
            "notes_ingest": True,
            "notes_pdf": bool(pdf_backend),
            "work_notes": True,
        },
        "install_hints": hints,
    }

    print()
    if missing_required:
        print("缺少必需依赖：" + ", ".join(missing_required))
    else:
        labels = {
            "subtitles": "字幕抓取",
            "bilibili_note": "B站图文抓取（专栏 / 图文动态）",
            "xiaohongshu_note": "小红书图文抓取",
            "xiaohongshu_video": "小红书视频抓取（音视频直连下载）",
            "xueqiu_note": "雪球图文抓取",
            "bilibili_links": "UP 主/合集/系列链接展开",
            "audio_transcribe_local": "本地转写",
            "srt_conversion": "字幕转 srt",
            "frame_extraction": "关键帧抽取",
            "notes_ingest": "本地笔记聚合（md / txt / html / docx）",
            "notes_pdf": "笔记聚合 PDF 文本抽取",
            "work_notes": "内容作品灵感笔记（D00–D15）",
        }
        enabled = [labels[key] for key, ok in payload["capabilities"].items() if ok]
        print("核心依赖就绪。可用能力：" + "、".join(enabled))
    for hint in hints:
        print("  安装: " + hint)

    print()
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    sys.exit(0 if payload["ok"] else 1)


if __name__ == "__main__":
    main()
