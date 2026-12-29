#!/usr/bin/env python3
"""语音转写：OpenAI Whisper API 或本地模型（faster-whisper / openai-whisper）。

输出带 [HH:MM:SS] 时间戳的纯文本，便于总结时回看定位。
"""

import argparse
import math
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import emit, find_audio_files, has_ffmpeg, has_ffprobe  # noqa: E402

API_LIMIT_MB = 24.0


def _label(seconds: float) -> str:
    total = int(round(float(seconds or 0)))
    return "{h:02d}:{m:02d}:{s:02d}".format(
        h=total // 3600, m=total % 3600 // 60, s=total % 60)


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _duration(path: Path):
    """用 ffprobe 取时长（秒）。失败返回 None。"""
    if not has_ffprobe():
        return None
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=60,
        )
        return float((out.stdout or "").strip())
    except (subprocess.SubprocessError, ValueError):
        return None


def split_audio(audio_path: Path, work_dir: Path, max_size_mb: float = API_LIMIT_MB):
    """超过 API 限制时按时间切片，返回 [(chunk_path, offset_seconds)]。"""
    size_mb = audio_path.stat().st_size / (1024 * 1024)
    if size_mb <= max_size_mb:
        return [(audio_path, 0.0)]

    if not has_ffmpeg():
        raise RuntimeError(
            "音频 {0:.1f}MB 超过 Whisper API 限制，切片需要 ffmpeg。"
            "请安装 ffmpeg 并确保在 PATH 中，或改用 --local".format(size_mb))

    duration = _duration(audio_path)
    if not duration:
        # 没有 ffprobe 时按 128kbps 粗略估算
        duration = size_mb * 8 * 1024 / 128

    pieces = max(2, math.ceil(size_mb / (max_size_mb * 0.9)))
    segment_seconds = max(60, int(duration / pieces) + 1)
    _log("音频 {0:.1f}MB，切分为约 {1} 段，每段 {2}s".format(size_mb, pieces, segment_seconds))

    chunk_dir = work_dir / "chunks"
    chunk_dir.mkdir(parents=True, exist_ok=True)
    for stale in chunk_dir.glob("chunk_*"):
        stale.unlink(missing_ok=True)

    suffix = audio_path.suffix.lower()
    pattern = str(chunk_dir / ("chunk_%03d" + (suffix if suffix else ".m4a")))
    codec = ["-c", "copy"] if suffix in (".m4a", ".mp3", ".aac", ".flac") else \
            ["-c:a", "aac", "-b:a", "128k"]

    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-i", str(audio_path), "-f", "segment",
           "-segment_time", str(segment_seconds)] + codec + [pattern]
    subprocess.run(cmd, check=True, capture_output=True)

    chunks, offset = [], 0.0
    for chunk in sorted(chunk_dir.glob("chunk_*")):
        chunks.append((chunk, offset))
        offset += _duration(chunk) or segment_seconds
    if not chunks:
        raise RuntimeError("ffmpeg 切片失败，未生成分片")
    return chunks


def transcribe_api(audio_path: Path, api_key: str, language=None, timestamps=False):
    try:
        from openai import OpenAI
    except ImportError:
        raise RuntimeError("缺少 openai 包，请执行：pip install openai")

    client = OpenAI(api_key=api_key)
    kwargs = {"model": "whisper-1"}
    if language:
        kwargs["language"] = language
    if timestamps:
        kwargs["response_format"] = "verbose_json"
        kwargs["timestamp_granularities"] = ["segment"]
    else:
        kwargs["response_format"] = "text"

    with open(audio_path, "rb") as handle:
        result = client.audio.transcriptions.create(file=handle, **kwargs)

    if not timestamps:
        return str(result), []

    segments = getattr(result, "segments", None) or []
    if not segments and isinstance(result, dict):
        segments = result.get("segments") or []
    pairs = []
    for seg in segments:
        seg_dict = seg if isinstance(seg, dict) else seg.model_dump()
        pairs.append((float(seg_dict.get("start") or 0), seg_dict.get("text") or ""))
    return getattr(result, "text", "") or " ".join(t for _, t in pairs), pairs


def _model_repo_id(model_name: str) -> str:
    """faster-whisper 模型名 → HuggingFace 仓库 id（用于判断是否已缓存）。"""
    if "/" in model_name:
        return model_name
    if model_name == "turbo":
        return "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
    if model_name == "large":
        return "Systran/faster-whisper-large-v3"
    return "Systran/faster-whisper-" + model_name


def _model_is_cached(model_name: str) -> bool:
    """本地 HF 缓存里是否已有该模型（快照目录里存在 model.bin 才算）。"""
    hub = os.environ.get("HF_HUB_CACHE")
    if not hub:
        base = os.environ.get("HF_HOME") or os.path.join(Path.home(), ".cache", "huggingface")
        hub = os.path.join(base, "hub")
    folder = "models--" + _model_repo_id(model_name).replace("/", "--")
    snapshots = Path(hub) / folder / "snapshots"
    try:
        return snapshots.is_dir() and any(snapshots.glob("*/model.bin"))
    except OSError:
        return False


def _enable_offline_if_cached(model_name: str) -> None:
    """模型已缓存时置 HF_HUB_OFFLINE=1：跳过联网校验，离线也能秒开。

    必须在 import huggingface_hub / faster_whisper 之前设置；
    用户显式设置过 HF_HUB_OFFLINE 时不覆盖，未缓存的模型保持联网以便下载。
    """
    if os.environ.get("HF_HUB_OFFLINE") is not None:
        return
    if _model_is_cached(model_name):
        os.environ["HF_HUB_OFFLINE"] = "1"
        _log("模型 {0} 已缓存，离线加载".format(model_name))


def _is_cuda_problem(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(token in message for token in ("cublas", "cudnn", "cuda", "gpu"))


def _load_local_model(model_name: str, device: str = "auto"):
    """优先 faster-whisper（不依赖系统 ffmpeg），退回 openai-whisper。"""
    _enable_offline_if_cached(model_name)
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        WhisperModel = None

    if WhisperModel is not None:
        resolved = device
        if device == "auto":
            try:
                import ctranslate2
                resolved = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:
                resolved = "unknown"
        _log("使用 faster-whisper，模型: {0}（device={1}）".format(model_name, resolved))
        # 探测失败（"unknown"）时交回 faster-whisper 自己按 auto 解析
        model_device = device if resolved == "unknown" else resolved
        last_error = None
        for name, compute in ((model_name, "int8"), (model_name, "default"),
                              ("large-v3", "default")):
            try:
                return ("faster", WhisperModel(name, device=model_device, compute_type=compute))
            except Exception as exc:  # 量化方式或模型名不被支持时换下一个组合
                last_error = exc
                _log("加载 {0}/{1} 失败：{2}".format(name, compute, exc))
        raise RuntimeError("faster-whisper 模型加载失败：" + str(last_error))

    try:
        import whisper  # openai-whisper
    except ImportError:
        raise RuntimeError(
            "未安装本地转写依赖。推荐：pip install faster-whisper"
            "（备选：pip install openai-whisper）")

    if not has_ffmpeg():
        raise RuntimeError("openai-whisper 需要系统 ffmpeg。请安装 ffmpeg，或改用 faster-whisper")

    _log("使用 openai-whisper，模型: " + model_name)
    return ("whisper", whisper.load_model(model_name))


def _is_vad_problem(exc: Exception) -> bool:
    """VAD 依赖 onnxruntime；缺失或加载失败时 faster-whisper 会直接抛错。"""
    message = str(exc).lower()
    return any(token in message for token in ("onnxruntime", "vad filter", "silero"))


def _faster_run(model, audio_path: Path, language):
    """跑一遍推理；VAD 不可用或把整段滤空时，关掉 VAD 重来。"""
    def run_pass(vad: bool):
        segments, info = model.transcribe(
            str(audio_path),
            language=language,
            vad_filter=vad,
            word_timestamps=False,
        )
        return [(seg.start, seg.text) for seg in segments], info

    use_vad = os.environ.get("WHISPER_DISABLE_VAD") != "1"
    if not use_vad:
        _log("WHISPER_DISABLE_VAD=1，跳过 VAD")
    try:
        pairs, info = run_pass(use_vad)
    except Exception as exc:
        if not use_vad or not _is_vad_problem(exc):
            raise
        # onnxruntime 缺失 / 动态库加载失败等：自动关闭 VAD 重试，无需用户配置
        _log("VAD 不可用（{0}），关闭 VAD 重试".format(exc))
        use_vad = False
        pairs, info = run_pass(False)
    if not pairs and use_vad:
        # 纯音乐、环境音或极轻的说话声可能被 VAD 全部滤掉
        _log("VAD 未检出语音，关闭 VAD 重试")
        pairs, info = run_pass(False)

    _log("检测语言: {0}（置信度 {1:.2f}），片段数 {2}".format(
        getattr(info, "language", "?"),
        float(getattr(info, "language_probability", 0) or 0),
        len(pairs)))
    return pairs, info


def transcribe_local(audio_path: Path, model_name="turbo", language=None, timestamps=True,
                     device="auto"):
    try:
        backend, model = _load_local_model(model_name, device=device)
    except Exception as exc:
        if device == "cpu" or not _is_cuda_problem(exc):
            raise
        _log("GPU 初始化失败（{0}），改用 CPU".format(exc))
        backend, model = _load_local_model(model_name, device="cpu")

    if backend == "faster":
        try:
            pairs, _ = _faster_run(model, audio_path, language)
        except Exception as exc:
            if not _is_cuda_problem(exc):
                raise
            # 有 N 卡但没装 CUDA 运行库时会失败，退回 CPU
            _log("GPU 推理不可用（{0}），改用 CPU 重试".format(exc))
            _, model = _load_local_model(model_name, device="cpu")
            pairs, _ = _faster_run(model, audio_path, language)

        full_text = " ".join(text.strip() for _, text in pairs)
        return full_text, pairs

    result = model.transcribe(str(audio_path), language=language)
    pairs = [(seg.get("start", 0.0), seg.get("text", "")) for seg in result.get("segments", [])]
    return result.get("text", ""), pairs


def _render(pairs, timestamps: bool, offset: float = 0.0) -> str:
    if not timestamps:
        return " ".join(text.strip() for _, text in pairs if text.strip())
    lines = []
    for start, text in pairs:
        text = (text or "").strip()
        if text:
            lines.append("[{0}] {1}".format(_label(float(start) + offset), text))
    return "\n".join(lines)


def transcribe(input_dir: str, output_path: str, api_key=None, local=False,
               model="turbo", language=None, timestamps=False, device="auto"):
    audio_files = find_audio_files(input_dir)
    if not audio_files:
        return {"success": False, "error": "目录中没有音频文件: " + str(input_dir),
                "hint": "先执行 download.py --audio 获取音频"}

    audio_path = audio_files[0]
    _log("音频: " + str(audio_path))
    work_dir = Path(output_path).parent
    work_dir.mkdir(parents=True, exist_ok=True)

    try:
        if local:
            full_text, pairs = transcribe_local(audio_path, model, language, timestamps, device)
            body = _render(pairs, timestamps) if pairs else full_text
            mode = "local"
        else:
            api_key = api_key or os.environ.get("OPENAI_API_KEY")
            if not api_key:
                return {"success": False,
                        "error": "未设置 OPENAI_API_KEY",
                        "hint": "设置环境变量，或加 --local 使用本地模型"}
            mode = "api"
            chunks = split_audio(Path(audio_path), work_dir)
            rendered = []
            for index, (chunk, offset) in enumerate(chunks, 1):
                _log("转写分片 {0}/{1}: {2}".format(index, len(chunks), chunk.name))
                text, pairs = transcribe_api(Path(chunk), api_key, language, timestamps)
                rendered.append(_render(pairs, timestamps, offset) if pairs else text)
                if len(chunks) > 1:
                    chunk.unlink(missing_ok=True)
            body = "\n".join(part for part in rendered if part)

        body = (body or "").strip()
        if not body:
            return {"success": False, "error": "转写结果为空，音频可能没有语音内容"}

        Path(output_path).write_text(body, encoding="utf-8")
        return {
            "success": True,
            "mode": mode,
            "input": str(audio_path),
            "output": str(output_path),
            "char_count": len(body),
            "has_timestamps": bool(timestamps),
        }

    except Exception as exc:  # noqa: BLE001 - 统一转成结构化错误
        return {"success": False, "error": str(exc)}


def main():
    parser = argparse.ArgumentParser(description="语音转文字（Whisper API / 本地模型）")
    parser.add_argument("--input-dir", required=True, help="包含音频文件的目录")
    parser.add_argument("--output", required=True, help="输出文本路径")
    parser.add_argument("--api-key", help="OpenAI API key（默认读 OPENAI_API_KEY）")
    parser.add_argument("--local", action="store_true", help="使用本地模型")
    parser.add_argument("--model", default="turbo",
                        help="本地模型: tiny/base/small/medium/large-v3/turbo")
    parser.add_argument("--language", help="语言代码，如 zh、en")
    parser.add_argument("--timestamps", action="store_true", help="输出带时间戳")
    parser.add_argument("--device", default="auto", choices=["cpu", "cuda", "auto"],
                        help="推理设备，默认 auto（优先 GPU，失败自动回落 CPU）")

    args = parser.parse_args()
    result = transcribe(
        input_dir=args.input_dir,
        output_path=args.output,
        api_key=args.api_key,
        local=args.local,
        model=args.model,
        language=args.language,
        timestamps=args.timestamps,
        device=args.device,
    )
    emit(result)
    sys.exit(0 if result.get("success") else 1)


if __name__ == "__main__":
    main()
