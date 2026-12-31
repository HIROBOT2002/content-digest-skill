#!/usr/bin/env python3
"""content-digest 冒烟测试：校验仓库结构、脚本可用性与离线端到端调用。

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
import time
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
        "https://www.bilibili.com/video/BV1xx411c7BF": "BV1xx411c7BF",
        "https://b23.tv/BV1xx411c7BF": "BV1xx411c7BF",
        "https://b23.tv/abcdef": "b23-abcdef",
        "https://www.xiaohongshu.com/explore/6411cf99000000001300b6d9": "6411cf99000000001300b6d9",
        "https://www.xiaohongshu.com/discovery/item/674051740000000007027a15?xsec_token=abc": "674051740000000007027a15",
        "http://xhslink.com/a/AbCd1234": "xhs-AbCd1234",
        "https://example.com/whatever": "video",
    }
    bad = {url: utils.extract_video_id(url) for url, want in cases.items()
           if utils.extract_video_id(url) != want}
    check("utils.extract_video_id 用例通过", not bad, str(bad) if bad else str(len(cases)) + " cases")
    check(
        "utils.detect_video_platform 用例通过（B站 / 小红书；未支持链接为 unknown）",
        utils.detect_video_platform("https://www.bilibili.com/video/BV1") == "bilibili"
        and utils.detect_video_platform("https://www.xiaohongshu.com/explore/6411cf99000000001300b6d9") == "xiaohongshu"
        and utils.detect_video_platform("http://xhslink.com/a/AbCd1234") == "xiaohongshu"
        and utils.detect_video_platform("https://www.youtube.com/watch?v=x") == "unknown"
        and utils.detect_video_platform("https://example.com/v/1") == "unknown",
    )


def _write(path, content):
    path.write_text(content, encoding="utf-8")


def test_extract_subtitles():
    with tempfile.TemporaryDirectory(prefix="content-digest_smoke_") as tmp:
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

    with tempfile.TemporaryDirectory(prefix="content-digest_smoke_") as tmp:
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
            "subtitles", "xiaohongshu_note", "audio_transcribe_local",
            "srt_conversion", "frame_extraction",
        }
        and "audio_transcribe_api" not in payload["capabilities"]
        and "openai_api_key" not in payload
        and isinstance(payload.get("missing_required"), list)
    )
    check(
        "setup_check 输出可解析 JSON 且含能力矩阵（不含 API 转写）",
        ok,
        "ok={0} missing={1}".format(payload.get("ok"), payload.get("missing_required")),
    )


def test_cli_help():
    scripts = ["download.py", "transcribe.py", "extract_subtitles.py", "extract_frames.py",
               "xhs_note.py"]
    bad = []
    for name in scripts:
        proc = run([sys.executable, SCRIPTS / name, "--help"])
        if proc.returncode != 0 or "usage" not in (proc.stdout or "").lower():
            bad.append(name)
    check(
        "主要脚本 --help 可运行",
        not bad,
        "failed={0}".format(bad) if bad else str(len(scripts)) + " scripts",
    )


def test_local_transcribe_only():
    proc = run([sys.executable, SCRIPTS / "transcribe.py", "--help"])
    help_text = (proc.stdout or "") + (proc.stderr or "")
    banned = ["--api" + "-key", "--lo" + "cal"]
    check(
        "transcribe 仅本地模型（无 API 参数）",
        proc.returncode == 0 and not any(flag in help_text for flag in banned),
    )


def test_no_online_transcribe_api():
    banned = ["OPENAI_API_KEY", "Whisper API", "--api-key", "openai_api_key", "transcribe_api"]
    hits = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts or "tests" in path.parts:
            continue
        if path.suffix.lower() not in (".py", ".md", ".env", ".txt", ".example") \
                and path.name != ".gitignore":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for token in banned:
            if token in text:
                hits.append(path.relative_to(ROOT).as_posix() + ":" + token)
    check("仓库（除测试外）无在线转写 API 残留", not hits, str(hits) if hits else "clean")


def test_no_youtube_residue():
    banned = ["youtube", "youtu.be"]
    hits = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts or "tests" in path.parts:
            continue
        if path.suffix.lower() not in (".py", ".md", ".env", ".txt", ".example") \
                and path.name != ".gitignore":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        for token in banned:
            if token in text:
                hits.append(path.relative_to(ROOT).as_posix() + ":" + token)
    check("仓库（除测试外）无 YouTube 残留", not hits, str(hits) if hits else "clean")


def _template_block(text):
    match = re.search(r"```markdown\s*\n(.*?)```", text, re.DOTALL)
    return match.group(1).strip() if match else ""


def test_note_template():
    skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    tpl_path = ROOT / "references" / "note_template.md"
    tpl_text = tpl_path.read_text(encoding="utf-8") if tpl_path.is_file() else ""
    block_skill = _template_block(skill_text)
    block_tpl = _template_block(tpl_text)
    must_have = [
        "# <原标题（去话题标签，不改写）>",
        "> <一句话结论：判断句，≤60 字，带对象或条件>",
        "`#领域/主题` `#类型` ｜ 关联：<>",
        '- <3–6 条（按定档），每条 ≤50 字：写事实、判断、数字；不写"作者介绍了…">',
        "## 附录",
        "- **来源**：<原标题> · <平台> · <UP 主/作者> · <YYYY-MM-DD 发布日> · <URL>",
        "- **素材与存疑**：",
        "- **生成**：content-digest · 定档 <S/M/L/XL>",
    ]
    rules = [
        "| S | ≤5 min / 1–3 图 | 3 条 | 1–2 节 · 合计 ≤300 字 | 550 字 | 1.5 分钟 |",
        "| M | 5–20 min / 4–9 图 | 3–4 条 | 2–3 节 · 合计 ≤300→600 字 | 900 字 | 3 分钟 |",
        "| L | 20–60 min / 10–18 图 | 3–5 条 | 3–5 节 · 合计 ≤900 字 | 1250 字 | 4 分钟 |",
        "| XL | >60 min / >18 图 | 4–6 条 | 4–6 节 · 合计 ≤1200 字 | 1600 字 | 5 分钟 |",
        "* 全篇 = 结论（≤60）+ 要点（每条 ≤50）+ 主题 + 行动（≤40），不含附录。",
        "**取档**：", "**原样引用**：", "**步骤、命令、代码**：",
        "**超额处理**：", "**减少字数的优先级**：", "**留空规则**：",
    ]
    ok = (
        tpl_path.is_file()
        and bool(block_skill) and block_skill == block_tpl
        and all(m in block_skill for m in must_have)
        and all(r in skill_text for r in rules)
        and all(r in tpl_text for r in rules)
        and "references/note_template.md" in skill_text
    )
    check(
        "笔记模板与定档规则：SKILL.md 与 references/note_template.md 一致且要素齐全",
        ok,
        "{0} chars template, {1} rules".format(len(block_skill), len(rules)),
    )


def test_download_commands_and_cookies():
    sys.path.insert(0, str(SCRIPTS))
    try:
        import download
        import xhs_note
    finally:
        sys.path.pop(0)

    bili = "https://www.bilibili.com/video/BV1xx411c7BF"
    cmd_video = download.build_command(bili, "out", "video")[0]
    fmt = cmd_video[cmd_video.index("-f") + 1]
    cmd_1080 = download.build_command(bili, "out", "video", max_height=1080)[0]
    fmt_1080 = cmd_1080[cmd_1080.index("-f") + 1]
    cmd_browser = download.build_command(bili, "out", "subs", cookies_from_browser="chrome")[0]
    cmd_file = download.build_command(bili, "out", "subs", cookies_file="c.txt")[0]
    cmd_raw = download.build_command(bili, "out", "subs", cookie="a1=x")[0]

    with tempfile.TemporaryDirectory(prefix="content-digest_smoke_") as tmp:
        ck = Path(tmp) / "cookies.txt"
        ck.write_text(
            "# Netscape HTTP Cookie File\n"
            ".xiaohongshu.com\tTRUE\t/\tFALSE\t0\tweb_session\tabc123\n"
            "#HttpOnly_.xiaohongshu.com\tTRUE\t/\tTRUE\t0\ta1\txyz789\n"
            ".bilibili.com\tTRUE\t/\tFALSE\t0\tSESSDATA\tbili\n",
            encoding="utf-8")
        header = xhs_note.cookie_header_from_file(ck)

    ok = (
        "height<=720" in fmt
        and "height<=1080" in fmt_1080
        and "--cookies-from-browser" in cmd_browser and "chrome" in cmd_browser
        and "--cookies" in cmd_file and "c.txt" in cmd_file
        and "--cookie" not in cmd_raw
        and header == "web_session=abc123; a1=xyz789"
    )
    check(
        "download 命令：视频默认 720p 上限 / --max-height 可调 / cookie 参数透传；小红书 cookies.txt 解析",
        ok,
        "fmt={0} header={1}".format(fmt, header),
    )


def test_transcribe_batch_and_thread_cap():
    sys.path.insert(0, str(SCRIPTS))
    try:
        import transcribe
    finally:
        sys.path.pop(0)

    class _Seg:
        def __init__(self, start, text):
            self.start, self.text = start, text

    class _Info:
        language = "zh"
        language_probability = 0.98

    class _FakeModel:
        def __init__(self):
            self.calls = []

        def transcribe(self, audio, **kwargs):
            self.calls.append(kwargs)
            return iter([_Seg(0.0, "你好"), _Seg(1.5, "世界")]), _Info()

    fake = _FakeModel()
    with tempfile.TemporaryDirectory(prefix="content-digest_smoke_") as tmp:
        audio = Path(tmp) / "a.m4a"
        audio.write_bytes(b"fake")
        pairs, _ = transcribe._faster_run(
            fake, audio, "zh", batch_size=8, beam_size=1, without_timestamps=True)
        pairs_plain, _ = transcribe._faster_run(fake, audio, "zh", batch_size=1)

    batching_ok = (
        pairs == [(0.0, "你好"), (1.5, "世界")]
        and pairs_plain == [(0.0, "你好"), (1.5, "世界")]
        and len(fake.calls) >= 2
        and fake.calls[0].get("beam_size") == 1
        and fake.calls[0].get("without_timestamps") is True
        and fake.calls[-1].get("beam_size") == transcribe.DEFAULT_BEAM_SIZE
        and fake.calls[-1].get("without_timestamps") is False
    )

    cpu_cap, _ = transcribe._job_thread_cap_info(device="cpu")
    orig_cuda = transcribe._cuda_available
    try:
        transcribe._cuda_available = lambda: False
        cap_nocuda, _ = transcribe._job_thread_cap_info(device="auto")
        transcribe._cuda_available = lambda: True
        cap_gpu, _ = transcribe._job_thread_cap_info(device="auto")
    finally:
        transcribe._cuda_available = orig_cuda

    expect_gpu = max(1, min(transcribe.MAX_JOB_THREADS, os.cpu_count() or 1))
    # Windows 下若本机有 pip 安装的 nvidia/*/bin，调用后应被加入 PATH（幂等、不抛错）
    import site as _site
    nv_dirs = []
    for sp in list(_site.getsitepackages()) + [str(Path(sys.prefix) / "Lib" / "site-packages")]:
        nv_dirs += [str(p) for p in sorted((Path(sp) / "nvidia").glob("*/bin")) if p.is_dir()]
    transcribe._ensure_nvidia_dll_paths()
    transcribe._ensure_nvidia_dll_paths()
    path_parts = os.environ.get("PATH", "").split(os.pathsep)
    dll_ok = True if os.name != "nt" else all(d in path_parts for d in nv_dirs)
    cap_ok = (
        transcribe.DEFAULT_BEAM_SIZE == 5
        and cpu_cap == 1 and cap_nocuda == 1 and cap_gpu == expect_gpu
        and transcribe.MAX_JOB_THREADS == 3
        and dll_ok
    )
    check(
        "transcribe 批推理：批路径不可用时回落逐段；beam/无时间戳参数透传；线程上限（GPU≤3，CPU/无 CUDA=1）；nvidia DLL 自动入 PATH",
        batching_ok and cap_ok,
        "pairs={0} beam={1} nots={2} caps=(cpu:{3}, nocuda:{4}, gpu:{5}) nv_dirs={6}".format(
            len(pairs), fake.calls[0].get("beam_size") if fake.calls else None,
            fake.calls[0].get("without_timestamps") if fake.calls else None,
            cpu_cap, cap_nocuda, cap_gpu, len(nv_dirs)),
    )


def test_transcribe_many_offline():
    sys.path.insert(0, str(SCRIPTS))
    try:
        import transcribe
    finally:
        sys.path.pop(0)

    import threading
    lock = threading.Lock()
    state = {"now": 0, "max": 0}

    class _FakeTranscriber:
        loads = 0

        def __init__(self, model_name="turbo", device="auto", batch_size=0, beam_size=5):
            type(self).loads += 1
            self.device = "auto"
            self.batch_size = batch_size
            self.beam_size = beam_size

        def run(self, audio_path, language=None, timestamps=True):
            with lock:
                state["now"] += 1
                state["max"] = max(state["max"], state["now"])
            time.sleep(0.15)
            with lock:
                state["now"] -= 1
            text = "内容:" + Path(audio_path).stem
            return text, [(0.0, text)]

    single_ok = parallel_ok = False
    multi = {}
    with tempfile.TemporaryDirectory(prefix="content-digest_smoke_") as tmp:
        tmp = Path(tmp)
        dir_a, dir_b = tmp / "a", tmp / "b"
        dir_a.mkdir()
        dir_b.mkdir()
        (dir_a / "a.m4a").write_bytes(b"x")
        (dir_b / "b.m4a").write_bytes(b"x")
        out_a, out_b = dir_a / "transcript.txt", dir_b / "transcript.txt"

        # 1) 顺序模式：模型只加载一次，按顺序处理多个音频
        orig_tr = transcribe._Transcriber
        transcribe._Transcriber = _FakeTranscriber
        try:
            single = transcribe.transcribe_many(
                [(str(dir_a), str(out_a)), (str(dir_b), str(out_b))],
                model="turbo", timestamps=True, device="cpu", workers=1)
        finally:
            transcribe._Transcriber = orig_tr
        single_ok = (
            single.get("success") is True and single.get("mode") == "local"
            and single.get("workers") == 1 and single.get("max_workers") == 1
            and len(single.get("jobs", [])) == 2
            and single["jobs"][0]["index"] == 1 and single["jobs"][1]["index"] == 2
            and _FakeTranscriber.loads == 1
            and out_a.is_file() and "[00:00:00] 内容:a" in out_a.read_text(encoding="utf-8")
            and out_b.is_file() and "[00:00:00] 内容:b" in out_b.read_text(encoding="utf-8")
        )

        # 2) 并发模式：多线程共享同一个模型（只加载一次），实际并发不超过上限，请求值被限制
        jobs = []
        for i in range(4):
            d = tmp / ("p{0}".format(i))
            d.mkdir()
            (d / "x.m4a").write_bytes(b"x")
            jobs.append((str(d), str(d / "t.txt")))

        _FakeTranscriber.loads = 0
        state["now"] = 0
        state["max"] = 0
        orig_cuda = transcribe._cuda_available
        transcribe._Transcriber = _FakeTranscriber
        transcribe._cuda_available = lambda: True
        try:
            multi = transcribe.transcribe_many(jobs, model="turbo", device="auto",
                                               batch_size=8, workers=9)
        finally:
            transcribe._Transcriber = orig_tr
            transcribe._cuda_available = orig_cuda
        expect_cap = max(1, min(transcribe.MAX_JOB_THREADS, os.cpu_count() or 1))
        parallel_ok = (
            multi.get("success") is True and multi.get("mode") == "parallel"
            and multi.get("workers") == expect_cap and multi.get("max_workers") == expect_cap
            and multi.get("beam_size") == 5
            and [j["index"] for j in multi.get("jobs", [])] == [1, 2, 3, 4]
            and _FakeTranscriber.loads == 1
            and state["max"] == expect_cap
        )

    # 3) 输入校验：缺音频的目录在加载模型前报错；CLI 参数个数不匹配报错
    bad = transcribe.transcribe_many([(str(Path(tmp) / "missing"), str(Path(tmp) / "x.txt"))])
    proc = run([sys.executable, SCRIPTS / "transcribe.py",
                "--input-dir", "a", "--input-dir", "b", "--output", "x"])
    try:
        cli_payload = parse_json_stdout(proc.stdout)
    except ValueError:
        cli_payload = {}
    cli_ok = (
        bad.get("success") is False and "没有音频文件" in str(bad.get("error"))
        and proc.returncode != 0 and cli_payload.get("success") is False
        and "数量不一致" in str(cli_payload.get("error"))
    )
    check(
        "transcribe 批量：共享单模型（只加载一次）；多线程并发受上限限制；CLI 参数校验",
        single_ok and parallel_ok and cli_ok,
        "loads={0} max_concurrent={1} workers={2}/{3}".format(
            _FakeTranscriber.loads, state["max"], multi.get("workers", "?"),
            multi.get("max_workers", "?")),
    )


def test_note_path():
    sys.path.insert(0, str(SCRIPTS))
    try:
        import note_path
    finally:
        sys.path.pop(0)
    with tempfile.TemporaryDirectory(prefix="content-digest_smoke_") as tmp:
        tmp = Path(tmp)
        info = tmp / "demo.info.json"
        info.write_text(json.dumps({
            "uploader": "测试博主",
            "title": "为什么你总是拖延？3 个方法 #效率# #自我管理[话题]#",
            "upload_date": "20261229",
        }, ensure_ascii=False), encoding="utf-8")
        res = note_path.resolve_note_path(base_dir=tmp, info_json=info, today="20261230")
        want_dir = tmp / "测试博主"
        want_name = "20261229-为什么你总是拖延-3-个方法.md"
        ok1 = (
            res["date"] == "20261229" and res["date_source"] == "publish"
            and Path(res["path"]) == want_dir / want_name and res["collision"] is False
        )
        want_dir.mkdir()
        (want_dir / want_name).write_text("old", encoding="utf-8")
        res2 = note_path.resolve_note_path(base_dir=tmp, info_json=info, today="20261230")
        ok2 = (
            res2["collision"] is True
            and Path(res2["alternative_path"]).name == "20261229-为什么你总是拖延-3-个方法-2.md"
        )
        res3 = note_path.resolve_note_path(
            base_dir=tmp, info={"uploader": "A/B", "title": ""}, today="20261230")
        ok3 = (
            res3["date"] == "20261230" and res3["date_source"] == "digest"
            and res3["author_dir"] == "A-B" and res3["title_slug"] == "未命名"
            and res3["filename"] == "20261230-未命名.md"
        )
        check(
            "note_path：<作者>/<yyyymmdd>-<标题>.md、发布日期优先、日期回退、冲突备选名",
            ok1 and ok2 and ok3,
            "{0} | {1}".format(res["filename"], res["date_source"]),
        )


def test_xhs_note():
    sys.path.insert(0, str(SCRIPTS))
    try:
        import xhs_note
        import download
    finally:
        sys.path.pop(0)

    note_id = "6411cf99000000001300b6d9"
    state = {
        "note": {
            "noteDetailMap": {
                note_id: {
                    "note": {
                        "noteId": note_id,
                        "type": "normal",
                        "title": "测试笔记标题",
                        "desc": "这是正文第一段。",
                        "user": {"userId": "u001", "nickname": "测试博主"},
                        "time": 1767000000000,
                        "ipLocation": "上海",
                        "imageList": [
                            {"urlDefault": "https://img.example.test/a.jpg",
                             "width": 1080, "height": 1440,
                             "infoList": [{"imageScene": "WB_DFT",
                                           "url": "https://img.example.test/a_dft.jpg"}]},
                            {"urlPre": "https://img.example.test/b.jpg",
                             "width": 1080, "height": 1440},
                        ],
                        "tagList": [{"name": "标签A"}, {"name": "标签B"}],
                        "interactInfo": {"likedCount": "1234", "collectedCount": "234"},
                    }
                }
            }
        }
    }
    html = ("<html><script>window.__INITIAL_STATE__="
            + json.dumps(state, ensure_ascii=False) + "</script></html>")
    parsed = xhs_note.parse_note_html(
        html, "https://www.xiaohongshu.com/explore/" + note_id)

    calls = []

    def fake_get(url, headers=None, timeout=30):
        calls.append(url)
        if "xhslink.com" in url:
            return (html.encode("utf-8"), "text/html; charset=utf-8",
                    "https://www.xiaohongshu.com/discovery/item/" + note_id + "?xsec_token=x")
        if "img.example.test" in url:
            return b"\xff\xd8\xff\xe0FAKEJPEG", "image/jpeg", url
        raise AssertionError("unexpected url: " + url)

    original_get = xhs_note._http_get
    original_probe = xhs_note.probe_note
    xhs_note._http_get = fake_get
    try:
        with tempfile.TemporaryDirectory(prefix="content-digest_smoke_") as tmp:
            tmp = Path(tmp)
            payload = xhs_note.fetch_note("http://xhslink.com/a/AbCd1234", tmp, timeout=5)
            info_path = tmp / (note_id + ".info.json")
            info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
            image_files = [Path(p) for p in payload.get("image_files", [])]
            ok = (
                payload.get("success") is True
                and payload.get("note_id") == note_id
                and payload.get("author") == "测试博主"
                and payload.get("upload_date") == "20251229"
                and payload.get("image_count") == 2
                and len(image_files) == 2 and all(p.is_file() and p.stat().st_size > 0 for p in image_files)
                and info.get("uploader") == "测试博主" and info.get("platform") == "xiaohongshu"
                and "https://img.example.test/a_dft.jpg" in calls
                and "https://img.example.test/a.jpg" not in calls
            )
            check(
                "xhs_note 离线端到端：短链解析 + 正文/元信息 + 图片下载 + 优先 WB_DFT 图源",
                ok and parsed.get("title") == "测试笔记标题"
                and parsed.get("tags") == ["标签A", "标签B"]
                and parsed.get("note_type") == "image",
                "author={0} date={1} images={2}".format(
                    payload.get("author"), payload.get("upload_date"), len(image_files)),
            )

            # 图文笔记请求 audio/video → 明确报错而不是让 yt-dlp 空跑
            xhs_note.probe_note = lambda url, **kw: {"has_video": False, "note_type": "image"}
            res_audio = download.download(
                "https://www.xiaohongshu.com/explore/" + note_id, tmp / "audio_try", mode="audio")
            res_note_on_bili = download.download(
                "https://www.bilibili.com/video/BV1xx411c7BF", tmp / "bili_try", mode="note")
            res_youtube = download.download(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ", tmp / "yt_try", mode="subs")
            check(
                "图文笔记拒绝 audio/video；note 模式拒绝 B站；YouTube 等未支持链接被拒绝",
                res_audio.get("success") is False and "图文笔记" in str(res_audio.get("error"))
                and res_note_on_bili.get("success") is False
                and "仅支持小红书" in str(res_note_on_bili.get("error"))
                and res_youtube.get("success") is False
                and "不支持的链接" in str(res_youtube.get("error"))
                and "仅支持 B站" in str(res_youtube.get("error")),
                str(res_audio.get("error"))[:60],
            )

            # 未登录/无效链接被重定向 → 明确的错误原因与可操作提示
            login_err = None
            try:
                xhs_note.parse_note_html(
                    "<html></html>",
                    "https://www.xiaohongshu.com/login?redirectPath=%2Fexplore%2F" + note_id)
            except xhs_note.NoteFetchError as exc:
                login_err = exc
            login_msg = str(login_err) if login_err else ""
            login_hint = getattr(login_err, "hint", "") or ""
            dead_err = None
            try:
                xhs_note.parse_note_html(
                    html, "https://www.xiaohongshu.com/404?error_code=300031&error_msg=x")
            except xhs_note.NoteFetchError as exc:
                dead_err = exc
            dead_msg = str(dead_err) if dead_err else ""
            dead_hint = getattr(dead_err, "hint", "") or ""
            check(
                "xhs_note 重定向识别：登录页 / 404 给出明确原因与获取指引",
                ("登录" in login_msg and "--cookies" in login_hint)
                and ("无法浏览" in dead_msg and "xsec_token" in dead_msg and "分享" in dead_hint),
                (dead_msg or login_msg or "no-error")[:48],
            )
    finally:
        xhs_note._http_get = original_get
        xhs_note.probe_note = original_probe


def test_extract_frames():
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        skip("extract_frames 双轨抽帧端到端", "未找到 ffmpeg/ffprobe")
        return
    with tempfile.TemporaryDirectory(prefix="content-digest_smoke_") as tmp:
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
    print("content-digest 冒烟测试 @ " + str(ROOT))
    print("=" * 60)
    for test in (test_structure, test_scripts_compile, test_utils, test_extract_subtitles,
                 test_setup_check, test_cli_help, test_local_transcribe_only,
                 test_no_online_transcribe_api, test_no_youtube_residue, test_note_template,
                 test_xhs_note, test_download_commands_and_cookies,
                 test_transcribe_batch_and_thread_cap, test_transcribe_many_offline,
                 test_note_path, test_extract_frames):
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
