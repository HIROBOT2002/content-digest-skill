#!/usr/bin/env python3
"""本地转写启动器（跨平台）：自动挑一个装了 faster-whisper 的解释器并调用 transcribe.py。

解释器优先级：环境变量 VIDEO_BRIEF_PYTHON > 当前解释器 > PATH 上的 python3 / python。
固定以本地模式调用（自动补 --local），其余参数原样透传给 transcribe.py。
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def _has_faster_whisper(python_exe: str) -> bool:
    try:
        result = subprocess.run([python_exe, "-c", "import faster_whisper"],
                                capture_output=True, timeout=30)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _candidate_interpreters():
    candidates = []

    def add(path):
        if path and path not in candidates:
            candidates.append(path)

    add(os.environ.get("VIDEO_BRIEF_PYTHON"))
    add(sys.executable)
    for name in ("python3", "python"):
        add(shutil.which(name))
    return candidates


def main() -> int:
    for python_exe in _candidate_interpreters():
        if not _has_faster_whisper(python_exe):
            continue
        script = Path(__file__).resolve().parent / "transcribe.py"
        args = sys.argv[1:]
        if "--local" not in args:
            args = ["--local"] + args
        return subprocess.call([python_exe, str(script)] + args)

    payload = {
        "success": False,
        "error": "未找到装有 faster-whisper 的 Python 解释器。"
                 "请执行 pip install faster-whisper，或用环境变量 "
                 "VIDEO_BRIEF_PYTHON 指定解释器路径。",
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 1


if __name__ == "__main__":
    sys.exit(main())
