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

from utils import ensure_ffmpeg_on_path  # noqa: E402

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


def probe_faster_whisper(python_exe: str) -> bool:
    """判断某个解释器能否 import faster_whisper。"""
    try:
        result = subprocess.run([python_exe, "-c", "import faster_whisper"],
                                capture_output=True, timeout=30)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def find_local_whisper_python():
    """找装有 faster-whisper 的解释器（探测顺序与 scripts/run_local.py 一致）。"""
    candidates = []

    def add(path):
        if path and path not in candidates:
            candidates.append(path)

    add(os.environ.get("VIDEO_BRIEF_PYTHON"))
    add(sys.executable)
    for name in ("python3", "python"):
        add(shutil.which(name))
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and probe_faster_whisper(candidate):
            return candidate
    return None


def install_hint(key: str) -> str:
    """与平台无关的安装提示（具体用哪种包管理器由使用方决定）。"""
    if key == "yt-dlp":
        return "pip install -U yt-dlp  （或用系统包管理器安装）"
    if key in ("ffmpeg", "ffprobe"):
        return "安装 ffmpeg/ffprobe 并加入 PATH，或设置 VIDEO_BRIEF_FFMPEG_DIR 指向其所在目录"
    if key == "openai":
        return "pip install openai  （并设置 OPENAI_API_KEY）"
    if key == "faster_whisper":
        return "pip install faster-whisper  （本地转写，推荐，无需系统 ffmpeg）"
    if key == "whisper":
        return "pip install openai-whisper  （需系统 ffmpeg，包体较大）"
    return ""


def main():
    system = platform.system()
    yt_dlp = check_command("yt-dlp", "--version")
    ffmpeg = check_command("ffmpeg", "-version")
    ffprobe = check_command("ffprobe", "-version")

    modules = {name: check_module(name)
               for name in ("openai", "faster_whisper", "whisper")}
    api_key = bool(os.environ.get("OPENAI_API_KEY"))
    venv_python = None
    if not (modules["faster_whisper"] or modules["whisper"]):
        venv_python = find_local_whisper_python()

    missing_required, degraded, hints = [], [], []

    print("=== video-brief 依赖检查 ===")
    print("系统: {0} / Python {1}".format(system, platform.python_version()))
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
        print("[OK]      faster-whisper  本地转写可用")
    elif modules["whisper"]:
        print("[OK]      openai-whisper  本地转写可用（需 ffmpeg）")
    elif venv_python:
        print("[OK]      本地转写   faster-whisper 可用（经 run_local.py，{0}）".format(venv_python))
    else:
        print("[DEGRADED] 本地转写  未安装 faster-whisper / openai-whisper")
        degraded.append("local_whisper")
        hints.append(install_hint("faster_whisper"))

    if modules["openai"] and api_key:
        print("[OK]      Whisper API   openai 包与 OPENAI_API_KEY 均已就绪")
    elif modules["openai"]:
        print("[DEGRADED] Whisper API   有 openai 包但未设置 OPENAI_API_KEY")
        degraded.append("openai_api_key")
    else:
        print("[DEGRADED] Whisper API   未安装 openai 包")
        degraded.append("openai")

    payload = {
        "ok": not missing_required,
        "system": system,
        "python": platform.python_version(),
        "commands": {"yt-dlp": yt_dlp, "ffmpeg": ffmpeg, "ffprobe": ffprobe},
        "python_modules": modules,
        "local_whisper_python": venv_python,
        "openai_api_key": api_key,
        "missing_required": missing_required,
        "degraded": sorted(set(degraded)),
        "capabilities": {
            "subtitles": bool(yt_dlp["installed"]),
            "audio_transcribe_api": bool(yt_dlp["installed"] and modules["openai"] and api_key),
            "audio_transcribe_local": bool(
                yt_dlp["installed"] and (modules["faster_whisper"] or modules["whisper"] or venv_python)),
            "srt_conversion": bool(ffmpeg["installed"]),
            "frame_extraction": bool(ffmpeg["installed"] and ffprobe["installed"]),
        },
        "install_hints": hints,
    }

    print()
    if missing_required:
        print("缺少必需依赖：" + ", ".join(missing_required))
    else:
        labels = {
            "subtitles": "字幕抓取",
            "audio_transcribe_api": "API 转写",
            "audio_transcribe_local": "本地转写",
            "srt_conversion": "字幕转 srt",
            "frame_extraction": "关键帧抽取",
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
