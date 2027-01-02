#!/usr/bin/env python3
"""本地转写启动器（跨平台）：自动挑一个装了 faster-whisper 的解释器并调用 transcribe.py。

解释器优先级：CONTENT_DIGEST_PYTHON（来自真实环境变量，或技能目录 config.env；可用
CONTENT_DIGEST_CONFIG 指定配置文件）> 当前解释器 > PATH 上的 python3 / python。
转写仅支持本地模型，其余参数原样透传给 transcribe.py。
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import load_config_file  # noqa: E402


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

    add(os.environ.get("CONTENT_DIGEST_PYTHON"))
    add(sys.executable)
    for name in ("python3", "python"):
        add(shutil.which(name))
    return candidates


def main() -> int:
    load_config_file()
    for python_exe in _candidate_interpreters():
        if not _has_faster_whisper(python_exe):
            continue
        script = Path(__file__).resolve().parent / "transcribe.py"
        return subprocess.call([python_exe, str(script)] + sys.argv[1:])

    payload = {
        "success": False,
        "error": "未找到装有 faster-whisper 的 Python 解释器。"
                 "请在技能目录 config.env 中设置 CONTENT_DIGEST_PYTHON（或设置同名环境变量），"
                 "或按 requirements-whisper.txt 安装 faster-whisper。",
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 1


if __name__ == "__main__":
    sys.exit(main())
