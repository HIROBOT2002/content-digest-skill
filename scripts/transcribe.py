#!/usr/bin/env python3
"""语音转写：仅使用本地 Whisper 模型（faster-whisper 优先，退回 openai-whisper）。

不依赖任何在线转写 API / API key。输出带 [HH:MM:SS] 时间戳的纯文本，
便于总结时回看定位。

性能选项：
- 单条音频内：faster-whisper 默认启用批推理（BatchedInferencePipeline，--batch-size 默认 8；
  传 1 关闭，逐段转写）。版本过旧或批推理失败时自动回落逐段模式。
- 多个音频之间：--input-dir / --output 可成对重复传入；--workers 控制进程级并发
  （默认 1=单进程只加载一次模型顺序处理；2+=多子进程并行；0=按空闲显存自动取上限）。
  并发数不超过按显存估算的上限；CPU 或显存未知时上限为 1。
"""

import argparse
import inspect
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import emit, find_audio_files, has_ffmpeg  # noqa: E402

DEFAULT_BATCH_SIZE = 8
VRAM_RESERVE_MB = 1024   # 给系统/显示留的余量
WORKER_RUNTIME_MB = 900  # 每进程：CUDA context + 激活/解码缓冲（估算）
BATCH_EXTRA_MB = 300     # 开批推理额外占用的显存（估算）
# faster-whisper 常见模型以 float16 加载时的权重显存（MB，估算偏保守）
MODEL_VRAM_MB = {
    "tiny": 160, "base": 300, "small": 500, "medium": 1600,
    "turbo": 1700, "large": 3200,
}
DEFAULT_MODEL_VRAM_MB = 2600


def _label(seconds: float) -> str:
    total = int(round(float(seconds or 0)))
    return "{h:02d}:{m:02d}:{s:02d}".format(
        h=total // 3600, m=total % 3600 // 60, s=total % 60)


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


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


def _cuda_available() -> bool:
    """ctranslate2 能否看到 CUDA 设备（faster-whisper 的 GPU 推理依赖它）。"""
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def _gpu_free_mem_mb():
    """用 nvidia-smi 查第一张卡的空闲显存（MiB）；查不到返回 None。"""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.isdigit():
            return int(line)
    return None


def _model_vram_mb(model_name: str) -> int:
    name = (model_name or "").lower()
    if name in MODEL_VRAM_MB:
        return MODEL_VRAM_MB[name]
    # 兼容 "large-v3-turbo"、带路径的自定义模型等写法
    for key in ("turbo", "tiny", "base", "small", "medium", "large"):
        if key in name:
            return MODEL_VRAM_MB[key]
    return DEFAULT_MODEL_VRAM_MB


def _estimate_worker_vram_mb(model_name: str, batch_size: int) -> int:
    """单个转写进程的显存估算（权重 + 运行时 + 批推理缓冲）。"""
    extra = BATCH_EXTRA_MB if int(batch_size or 0) > 1 else 0
    return _model_vram_mb(model_name) + WORKER_RUNTIME_MB + extra


def _worker_cap_info(device="auto", model="turbo", batch_size=DEFAULT_BATCH_SIZE):
    """进程级并发上限 (cap, 说明)：CPU 或显存未知时恒为 1，GPU 按空闲显存估算。"""
    if device == "cpu":
        return 1, "cpu（推理本身多线程，顺序批量即可）"
    if not _cuda_available():
        return 1, "未检测到可用 CUDA（ctranslate2），按单进程处理"
    free_mb = _gpu_free_mem_mb()
    if free_mb is None:
        return 1, "无法读取空闲显存（nvidia-smi 不可用），保守取 1"
    per_worker = _estimate_worker_vram_mb(model, batch_size)
    usable = max(0, int(free_mb) - VRAM_RESERVE_MB)
    cap = max(1, usable // per_worker)
    return int(cap), "空闲显存 {0} MB / 单进程约 {1} MB".format(free_mb, per_worker)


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
        # GPU 优先 float16（速度快、精度好）；不支持再退 int8 / default。
        # CPU 上 float16 不可用，直接用 int8。
        if resolved == "cpu":
            attempts = ((model_name, "int8"), (model_name, "default"), ("large-v3", "default"))
        else:
            attempts = ((model_name, "float16"), (model_name, "int8"),
                        (model_name, "default"), ("large-v3", "default"))
        last_error = None
        for name, compute in attempts:
            try:
                model = WhisperModel(name, device=model_device, compute_type=compute)
                _log("模型加载成功：{0}（device={1}, compute_type={2}）".format(
                    name, model_device, compute))
                return ("faster", model)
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


def _segment_pairs(segments):
    return [(seg.start, seg.text) for seg in segments]


def _run_with_vad_retry(run_pass):
    """跑一遍推理（run_pass(vad: bool) -> (pairs, info)）；
    VAD 不可用或把整段滤空时，关掉 VAD 重来。"""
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


def _make_batched_runner(model, audio_path, language, batch_size):
    """返回批推理的 run_pass(vad)。faster-whisper 新旧版本 batch_size 位置不同：
    旧版在 BatchedInferencePipeline(model, batch_size=...) 构造参数，
    新版在 transcribe(..., batch_size=...)。兼容不了时抛异常，由调用方回落逐段。"""
    from faster_whisper import BatchedInferencePipeline

    init_params = inspect.signature(BatchedInferencePipeline.__init__).parameters
    transcribe_params = inspect.signature(BatchedInferencePipeline.transcribe).parameters
    if "batch_size" in init_params:
        pipeline = BatchedInferencePipeline(model=model, batch_size=batch_size)
        extra = {}
    elif "batch_size" in transcribe_params:
        pipeline = BatchedInferencePipeline(model=model)
        extra = {"batch_size": batch_size}
    else:
        raise RuntimeError("当前 faster-whisper 不支持批推理 batch_size")

    def run_pass(vad):
        segments, info = pipeline.transcribe(
            str(audio_path), language=language, vad_filter=vad,
            word_timestamps=False, without_timestamps=False, **extra)
        return _segment_pairs(segments), info

    return run_pass


def _faster_run(model, audio_path: Path, language, batch_size=0):
    """faster-whisper 推理：batch_size>1 时优先批推理，不可用/失败自动回落逐段。"""
    def sequential(vad):
        segments, info = model.transcribe(
            str(audio_path), language=language,
            vad_filter=vad, word_timestamps=False)
        return _segment_pairs(segments), info

    batch_size = int(batch_size or 0)
    if batch_size > 1:
        try:
            batched = _make_batched_runner(model, audio_path, language, batch_size)
        except Exception as exc:  # 版本过旧 / 不支持 / 尚未安装
            _log("批推理不可用（{0}），改用逐段模式".format(exc))
        else:
            _log("启用批推理（batch_size={0}）".format(batch_size))
            try:
                return _run_with_vad_retry(batched)
            except Exception as exc:
                # VAD 问题、旧版不支持的参数、显存不足等：统一回落逐段路径
                _log("批推理失败（{0}），改用逐段模式".format(exc))
    return _run_with_vad_retry(sequential)


class _Transcriber:
    """加载一次模型，可连续转写多个音频；GPU 不可用时整批复用 CPU 模型。"""

    def __init__(self, model_name="turbo", device="auto", batch_size=0):
        self.model_name = model_name
        self.device = device
        self.batch_size = int(batch_size or 0)
        try:
            self.backend, self.model = _load_local_model(model_name, device=device)
        except Exception as exc:
            if device == "cpu" or not _is_cuda_problem(exc):
                raise
            _log("GPU 初始化失败（{0}），改用 CPU".format(exc))
            self.device = "cpu"
            self.backend, self.model = _load_local_model(model_name, device="cpu")

    def run(self, audio_path: Path, language=None):
        if self.backend == "faster":
            try:
                pairs, _ = _faster_run(self.model, audio_path, language, batch_size=self.batch_size)
            except Exception as exc:
                if not _is_cuda_problem(exc):
                    raise
                # 有 N 卡但没装 CUDA 运行库时会失败，退回 CPU
                _log("GPU 推理不可用（{0}），改用 CPU 重试".format(exc))
                self.device = "cpu"
                self.backend, self.model = _load_local_model(self.model_name, device="cpu")
                pairs, _ = _faster_run(self.model, audio_path, language, batch_size=self.batch_size)

            full_text = " ".join(text.strip() for _, text in pairs)
            return full_text, pairs

        result = self.model.transcribe(str(audio_path), language=language)
        pairs = [(seg.get("start", 0.0), seg.get("text", "")) for seg in result.get("segments", [])]
        return result.get("text", ""), pairs


def transcribe_local(audio_path: Path, model_name="turbo", language=None, timestamps=True,
                     device="auto", batch_size=0):
    transcriber = _Transcriber(model_name, device=device, batch_size=batch_size)
    return transcriber.run(audio_path, language=language)


def _render(pairs, timestamps: bool) -> str:
    if not timestamps:
        return " ".join(text.strip() for _, text in pairs if text.strip())
    lines = []
    for start, text in pairs:
        text = (text or "").strip()
        if text:
            lines.append("[{0}] {1}".format(_label(float(start)), text))
    return "\n".join(lines)


def _transcribe_file(audio_path: Path, output_path: str, transcriber, language=None,
                     timestamps=False, batch_size=0):
    _log("音频: " + str(audio_path))
    work_dir = Path(output_path).parent
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        full_text, pairs = transcriber.run(audio_path, language=language)
        body = _render(pairs, timestamps) if pairs else full_text
        body = (body or "").strip()
        if not body:
            return {"success": False, "input": str(audio_path), "output": str(output_path),
                    "error": "转写结果为空，音频可能没有语音内容"}

        Path(output_path).write_text(body, encoding="utf-8")
        result = {
            "success": True,
            "mode": "local",
            "input": str(audio_path),
            "output": str(output_path),
            "char_count": len(body),
            "has_timestamps": bool(timestamps),
        }
        if int(batch_size or 0) > 0:
            result["batch_size"] = int(batch_size)
        return result
    except Exception as exc:  # noqa: BLE001 - 统一转成结构化错误
        return {"success": False, "input": str(audio_path), "output": str(output_path),
                "error": str(exc)}


def transcribe(input_dir: str, output_path: str, model="turbo", language=None,
               timestamps=False, device="auto", batch_size=0):
    audio_files = find_audio_files(input_dir)
    if not audio_files:
        return {"success": False, "error": "目录中没有音频文件: " + str(input_dir),
                "hint": "先执行 download.py --audio 获取音频"}

    audio_path = audio_files[0]
    try:
        transcriber = _Transcriber(model, device=device, batch_size=batch_size)
    except Exception as exc:
        return {"success": False, "error": str(exc)}
    return _transcribe_file(audio_path, output_path, transcriber,
                            language=language, timestamps=timestamps, batch_size=batch_size)


def _run_jobs_single(specs, model, language, timestamps, device, batch_size):
    try:
        transcriber = _Transcriber(model, device=device, batch_size=batch_size)
    except Exception as exc:
        return [{"index": s["index"], "input_dir": s["input_dir"], "input": s["audio"],
                 "output": s["output"], "success": False, "error": str(exc)} for s in specs]
    results = []
    for spec in specs:
        result = _transcribe_file(Path(spec["audio"]), spec["output"], transcriber,
                                  language=language, timestamps=timestamps, batch_size=batch_size)
        result["index"] = spec["index"]
        result["input_dir"] = spec["input_dir"]
        results.append(result)
    return results


def _worker_command(spec, model, language, timestamps, device, batch_size):
    cmd = [sys.executable, str(Path(__file__).resolve()),
           "--input-dir", spec["input_dir"], "--output", spec["output"],
           "--model", str(model), "--batch-size", str(int(batch_size or 0)),
           "--device", str(device)]
    if language:
        cmd += ["--language", str(language)]
    if timestamps:
        cmd += ["--timestamps"]
    return cmd


def _run_worker_process(cmd):
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def _parse_worker_payload(proc, spec):
    text = (proc.stdout or "").strip()
    try:
        payload = json.loads(text)
        if not isinstance(payload, dict):
            raise ValueError("不是 JSON 对象")
    except ValueError:
        payload = {
            "success": False,
            "error": "转写子进程输出无法解析（退出码 {0}）".format(proc.returncode),
            "stderr_tail": (proc.stderr or "").strip()[-800:],
        }
    result = dict(payload)
    result.setdefault("input", spec["audio"])
    result.setdefault("output", spec["output"])
    result["index"] = spec["index"]
    result["input_dir"] = spec["input_dir"]
    return result


def _run_jobs_parallel(specs, model, language, timestamps, device, batch_size, workers):
    def run_one(spec):
        cmd = _worker_command(spec, model, language, timestamps, device, batch_size)
        proc = _run_worker_process(cmd)
        return _parse_worker_payload(proc, spec)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(run_one, specs))
    results.sort(key=lambda r: r.get("index", 0))
    return results


def transcribe_many(jobs, model="turbo", language=None, timestamps=False,
                    device="auto", batch_size=0, workers=1):
    """批量转写多个 (input_dir, output_path)。

    workers: 1=单进程顺序（默认，模型只加载一次）；2+=子进程并行（超过上限自动限制）；
    0=自动（用满按设备/显存估算的上限）。
    """
    if not jobs:
        return {"success": False, "error": "没有待转写的任务"}

    specs = []
    for index, pair in enumerate(jobs, 1):
        input_dir, output_path = pair
        audio_files = find_audio_files(input_dir)
        if not audio_files:
            return {"success": False, "index": index, "input_dir": str(input_dir),
                    "error": "目录中没有音频文件: " + str(input_dir),
                    "hint": "先执行 download.py --audio 获取音频"}
        specs.append({"index": index, "input_dir": str(input_dir),
                      "audio": str(audio_files[0]), "output": str(output_path)})

    batch_size = int(batch_size or 0)
    cap, cap_note = _worker_cap_info(device=device, model=model, batch_size=batch_size)
    requested = int(workers or 0)
    if requested <= 0:
        chosen = min(cap, len(specs))
    else:
        chosen = min(requested, cap, len(specs))
        if requested > chosen:
            _log("请求 --workers {0}，按上限 {1}（{2}）限制为 {3}".format(
                requested, cap, cap_note, chosen))
    if chosen > 1 and not _model_is_cached(model):
        _log("模型 {0} 尚未缓存，先单进程顺序转写（避免多进程同时下载）".format(model))
        chosen = 1

    if chosen <= 1:
        _log("批量转写 {0} 个音频：单进程顺序（模型只加载一次）；并发上限 {1}（{2}）".format(
            len(specs), cap, cap_note))
        results = _run_jobs_single(specs, model, language, timestamps, device, batch_size)
        mode = "local"
    else:
        _log("批量转写 {0} 个音频：{1} 个并行进程（上限 {2}，{3}）".format(
            len(specs), chosen, cap, cap_note))
        results = _run_jobs_parallel(specs, model, language, timestamps, device, batch_size, chosen)
        mode = "parallel"

    return {
        "success": all(r.get("success") for r in results),
        "mode": mode,
        "workers": chosen,
        "max_workers": cap,
        "batch_size": batch_size,
        "jobs": results,
    }


def main():
    parser = argparse.ArgumentParser(description="语音转文字（仅本地 Whisper 模型，不使用在线 API）")
    parser.add_argument("--input-dir", action="append", required=True,
                        help="包含音频文件的目录；可成对重复，批量转写多个音频")
    parser.add_argument("--output", action="append", required=True,
                        help="输出文本路径；与 --input-dir 一一对应，可成对重复")
    parser.add_argument("--model", default="turbo",
                        help="本地模型: tiny/base/small/medium/large-v3/turbo")
    parser.add_argument("--language", help="语言代码，如 zh、en")
    parser.add_argument("--timestamps", action="store_true", help="输出带时间戳")
    parser.add_argument("--device", default="auto", choices=["cpu", "cuda", "auto"],
                        help="推理设备，默认 auto（优先 GPU，失败自动回落 CPU）")
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE,
                        help="批推理窗口数（默认 {0}；1=关闭，逐段转写）".format(DEFAULT_BATCH_SIZE))
    parser.add_argument("--workers", type=int, default=1,
                        help="多个音频时的并发进程数：1=单进程顺序（默认，只加载一次模型），"
                             "2+=并行（超过显存上限会被限制），0=自动用满上限")

    args = parser.parse_args()

    if len(args.input_dir) != len(args.output):
        emit({"success": False,
              "error": "--input-dir 与 --output 数量不一致：{0} vs {1}".format(
                  len(args.input_dir), len(args.output))})
        sys.exit(1)

    batch_size = max(0, int(args.batch_size))

    if len(args.input_dir) == 1:
        result = transcribe(
            input_dir=args.input_dir[0],
            output_path=args.output[0],
            model=args.model,
            language=args.language,
            timestamps=args.timestamps,
            device=args.device,
            batch_size=batch_size,
        )
    else:
        result = transcribe_many(
            list(zip(args.input_dir, args.output)),
            model=args.model,
            language=args.language,
            timestamps=args.timestamps,
            device=args.device,
            batch_size=batch_size,
            workers=args.workers,
        )
    emit(result)
    sys.exit(0 if result.get("success") else 1)


if __name__ == "__main__":
    main()
