#!/usr/bin/env python3
"""本地转写启动器（跨平台）：自动挑一个装了 faster-whisper 的解释器并调用 transcribe.py。

解释器优先级：CONTENT_DIGEST_PYTHON（真实环境变量或技能目录 config.env；可用
CONTENT_DIGEST_CONFIG 指定配置文件）> 当前解释器 > PATH 上的 python3 / python >
常见 venv 目录（~/venvs/*、~/.venvs/*、~/.virtualenvs/*；Windows 另有 <盘符>:/venvs/*）。
首次运行 setup_check.py 会把探测到的解释器写入 config.env；转写仅支持本地模型，
其余参数原样透传给 transcribe.py。
"""

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import find_whisper_python, load_config_file  # noqa: E402


def main() -> int:
    load_config_file()
    python_exe, _ = find_whisper_python()
    if python_exe:
        script = Path(__file__).resolve().parent / "transcribe.py"
        return subprocess.call([python_exe, str(script)] + sys.argv[1:])

    payload = {
        "success": False,
        "error": "未找到装有 faster-whisper 的 Python 解释器。"
                 "运行 python scripts/setup_check.py 会自动探测并写入 config.env（CONTENT_DIGEST_PYTHON）；"
                 "也可手动在 config.env 设置该键，或按 requirements-whisper.txt 安装 faster-whisper。",
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 1


if __name__ == "__main__":
    sys.exit(main())
