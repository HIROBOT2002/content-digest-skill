#!/usr/bin/env python3
"""video-brief 冒烟测试：校验仓库结构、脚本可用性与一次离线端到端调用。

仅使用标准库，不依赖网络；需要 ffmpeg/ffprobe 的抽帧用例在缺失时自动跳过。

用法：
    python tests/smoke_test.py
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
CHILD_ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")

_results = []


def check(name, ok, detail=""):
    ok = bool(ok)
    _results.append((name, ok))
    line = ("[PASS] " if ok else "[FAIL] ") + name
    if detail:
        line += " -- " + str(detail)
    print(line)
    return ok


def skip(name, reason):
    _results.append((name, True))
    print("[SKIP] " + name + " -- " + reason)


def run(args, timeout=180):
    return subprocess.run(
        [str(a) for a in args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, env=CHILD_ENV,
    )


def parse_json_stdout(stdout):
    """脚本约定 stdout 输出 JSON；setup_check 在 JSON 之前还有人类可读日志。"""
    text = (stdout or "").strip()
    start = text.find("{")
    while start != -1:
        try:
            return json.loads(text[start:])
        except json.JSONDecodeError:
            start = text.find("{", start + 1)
    raise ValueError("stdout 中没有可解析的 JSON: " + text[:200])


def frontmatter_value(fm, key):
    match = re.search(r"^" + re.escape(key) + r":[ \t]*(.*?)[ \t]*$", fm, re.MULTILINE)
    return match.group(1).strip() if match else ""


def repo_name_from_git():
    """origin 远程的仓库名：直接 git clone 后检出目录可以叫仓库名，安装目录则必须是技能名。"""
    try:
        proc = subprocess.run(
            ["git", "-C", str(ROOT), "remote", "get-url", "origin"],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    url = (proc.stdout or "").strip().rstrip("/")
    if url.endswith(".git"):
        url = url[:-4]
    return url.split("/")[-1] if url else ""


def test_structure():
    skill_md = ROOT / "SKILL.md"
    if not check("SKILL.md 存在", skill_md.is_file()):
        return
    text = skill_md.read_text(encoding="utf-8")
    match = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.DOTALL)
    fm = match.group(1) if match else ""
    name = frontmatter_value(fm, "name")
    description = frontmatter_value(fm, "description")

    check("frontmatter 可解析且包含 name/description", bool(match and name and description))
    repo_name = repo_name_from_git()
    dir_ok = ROOT.name == name or (bool(repo_name) and ROOT.name == repo_name)
    check(
        "name 符合规范且与目录名一致（仓库检出目录允许为仓库名）",
        bool(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name))
        and len(name) <= 64
        and dir_ok,
        "name={0} dir={1} repo={2}".format(name, ROOT.name, repo_name or "-"),
    )
    check(
        "description 长度在 1..1024 字符内",
        1 <= len(description) <= 1024,
        str(len(description)) + " chars",
    )
    line_count = len(text.splitlines())
    check("SKILL.md 不超过 500 行", line_count <= 500, str(line_count) + " lines")

    refs = sorted(set(re.findall(r"(?:scripts|references|assets)/[A-Za-z0-9_.\-/]+", text)))
    missing = [r for r in refs if not (ROOT / r.rstrip("/")).exists()]
    check(
        "SKILL.md 引用的相对路径均存在",
        not missing,
        "missing={0}".format(missing) if missing else str(len(refs)) + " refs",
    )


def test_scripts_compile():
    scripts = sorted(SCRIPTS.glob("*.py"))
    failed = []
    for script in scripts:
        try:
            compile(script.read_text(encoding="utf-8"), str(script), "exec")
        except SyntaxError as exc:
            failed.append("{0}: {1}".format(script.name, exc))
    check(
        "scripts/ 下全部脚本语法正确",
        bool(scripts) and not failed,
        "; ".join(failed) or str(len(scripts)) + " files",
    )


def test_utils():
    sys.path.insert(0, str(SCRIPTS))
    try:
        import utils
    finally:
        sys.path.pop(0)

    cases = {
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ": "dQw4w9WgXcQ",
        "https://youtu.be/dQw4w9WgXcQ": "dQw4w9WgXcQ",
        "https://www.youtube.com/shorts/abc123XYZ": "abc123XYZ",
        "https://www.bilibili.com/video/BV1xx411c7BF": "BV1xx411c7BF",
        "https://b23.tv/BV1xx411c7BF": "BV1xx411c7BF",
        "https://b23.tv/abcdef": "b23-abcdef",
    }
    bad = {url: utils.extract_video_id(url) for url, want in cases.items()
           if utils.extract_video_id(url) != want}
    check("utils.extract_video_id 用例通过", not bad, str(bad) if bad else str(len(cases)) + " cases")
    check(
        "utils.detect_video_platform 用例通过",
        utils.detect_video_platform("https://www.youtube.com/watch?v=x") == "youtube"
        and utils.detect_video_platform("https://www.bilibili.com/video/BV1") == "bilibili",
    )


def _write(path, content):
    path.write_text(content, encoding="utf-8")


def test_extract_subtitles():
    with tempfile.TemporaryDirectory(prefix="video-brief_smoke_") as tmp:
        tmp = Path(tmp)
        _write(tmp / "demo.info.json", json.dumps({"title": "demo", "duration": 120}))
        long_line1 = "这是一段用于验证字幕解析的中文内容，时间戳应被保留。" * 6
        long_line2 = "第二段字幕用于补足文本长度并检查覆盖率是否正确计算。" * 6
        srt_ok = (
            "1\n00:00:00,000 --> 00:00:04,000\n" + long_line1 + "\n\n"
            "2\n00:01:30,000 --> 00:01:58,000\n" + long_line2 + "\n"
        )
        _write(tmp / "demo.zh-Hans.srt", srt_ok)
        out = tmp / "transcript.txt"
        proc = run([sys.executable, SCRIPTS / "extract_subtitles.py",
                    "--input-dir", tmp, "--output", out, "--timestamps"])
        payload = parse_json_stdout(proc.stdout)
        body = out.read_text(encoding="utf-8") if out.exists() else ""
        check(
            "extract_subtitles 端到端：时间戳 + 覆盖率 + verdict=ok",
            proc.returncode == 0 and payload.get("success") is True
            and payload.get("verdict") == "ok"
            and isinstance(payload.get("coverage"), float) and 0.9 <= payload["coverage"] <= 1.0
            and "[00:00:00]" in body and "[00:01:30]" in body,
            "coverage={0} verdict={1}".format(payload.get("coverage"), payload.get("verdict")),
        )

    with tempfile.TemporaryDirectory(prefix="video-brief_smoke_") as tmp:
        tmp = Path(tmp)
        _write(tmp / "short.info.json", json.dumps({"title": "short", "duration": 60}))
        _write(tmp / "short.en.srt", "1\n00:00:00,000 --> 00:00:02,000\nshort\n")
        proc = run([sys.executable, SCRIPTS / "extract_subtitles.py",
                    "--input-dir", tmp, "--output", tmp / "t.txt"])
        payload = parse_json_stdout(proc.stdout)
        check(
            "extract_subtitles 覆盖不足判定",
            str(payload.get("verdict", "")).startswith("insufficient"),
            str(payload.get("verdict")),
        )


def test_setup_check():
    proc = run([sys.executable, SCRIPTS / "setup_check.py"])
    try:
        payload = parse_json_stdout(proc.stdout)
    except ValueError as exc:
        check("setup_check 输出可解析 JSON", False, str(exc))
        return
    ok = (
        proc.returncode in (0, 1)
        and isinstance(payload.get("capabilities"), dict)
        and set(payload["capabilities"]) >= {
            "subtitles", "audio_transcribe_api", "audio_transcribe_local",
            "srt_conversion", "frame_extraction",
        }
        and isinstance(payload.get("missing_required"), list)
    )
    check(
        "setup_check 输出可解析 JSON 且含能力矩阵",
        ok,
        "ok={0} missing={1}".format(payload.get("ok"), payload.get("missing_required")),
    )


def test_cli_help():
    scripts = ["download.py", "transcribe.py", "extract_subtitles.py", "extract_frames.py"]
    bad = []
    for name in scripts:
        proc = run([sys.executable, SCRIPTS / name, "--help"])
        if proc.returncode != 0 or "usage" not in (proc.stdout or "").lower():
            bad.append(name)
    check(
        "四个主要脚本 --help 可运行",
        not bad,
        "failed={0}".format(bad) if bad else str(len(scripts)) + " scripts",
    )


def test_extract_frames():
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        skip("extract_frames 双轨抽帧端到端", "未找到 ffmpeg/ffprobe")
        return
    with tempfile.TemporaryDirectory(prefix="video-brief_smoke_") as tmp:
        tmp = Path(tmp)
        video = tmp / "sample.mp4"
        make = run([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=red:s=160x120:d=2:r=5",
            "-f", "lavfi", "-i", "color=c=blue:s=160x120:d=2:r=5",
            "-f", "lavfi", "-i", "color=c=green:s=160x120:d=2:r=5",
            "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
            "-map", "[v]", "-pix_fmt", "yuv420p", str(video),
        ])
        if make.returncode != 0 or not video.exists():
            check("extract_frames 双轨抽帧端到端", False, (make.stderr or "")[:200])
            return
        frames_dir = tmp / "frames"
        proc = run([sys.executable, SCRIPTS / "extract_frames.py",
                    "--input", video, "--output-dir", frames_dir, "--max-frames", "6"])
        try:
            payload = parse_json_stdout(proc.stdout)
        except ValueError as exc:
            check("extract_frames 双轨抽帧端到端", False, str(exc))
            return
        manifest = frames_dir / "frames.json"
        frames = payload.get("frames") or []
        ok = (
            proc.returncode == 0 and payload.get("success") is True
            and manifest.is_file() and 1 <= len(frames) <= 6
            and all(Path(f["file"]).is_file() for f in frames)
            and all(f.get("trigger") in ("anchor", "scene") for f in frames)
            and isinstance(payload.get("coverage"), dict)
            and "max_gap_seconds" in payload["coverage"]
        )
        check(
            "extract_frames 双轨抽帧端到端（frames.json + 实际时间戳）",
            ok,
            "frames={0} coverage={1}".format(payload.get("frame_count"), payload.get("coverage")),
        )


def main():
    print("video-brief 冒烟测试 @ " + str(ROOT))
    print("=" * 60)
    for test in (test_structure, test_scripts_compile, test_utils, test_extract_subtitles,
                 test_setup_check, test_cli_help, test_extract_frames):
        try:
            test()
        except Exception as exc:  # noqa: BLE001 - 单个用例异常不应中断整体测试
            check(test.__name__ + " 未抛异常", False, "{0}: {1}".format(type(exc).__name__, exc))
    passed = sum(1 for _, ok in _results if ok)
    failed = len(_results) - passed
    print("=" * 60)
    print("结果: {0} 通过 / {1} 失败（共 {2} 项）".format(passed, failed, len(_results)))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
