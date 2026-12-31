#!/usr/bin/env python3
"""语音转写：仅使用本地 Whisper 模型（faster-whisper 优先，退回 openai-whisper）。

不依赖任何在线转写 API / API key。输出带 [HH:MM:SS] 时间戳的纯文本，
便于总结时回看定位。

性能选项：
- 单条音频内：faster-whisper 默认启用批推理（BatchedInferencePipeline，--batch-size 默认 8；
  传 1 关闭，逐段转写）。版本过旧或批推理失败时自动回落逐段模式。
- 多音频之间：--input-dir / --output 可成对重复传入；--workers 控制作业线程数
  （默认 0=自动，GPU 下取上限；1=顺序；2+=并发线程）。所有作业共享同一个已加载模型：
  不重复加载模型/不复制显存，GPU 推理由 CTranslate2 串行排队，线程只把某条音频的
  CPU 预处理（解码 / VAD / 特征提取）与另一条音频的 GPU 推理重叠起来。
  实测并发线程超过 3 个反而变慢（GIL 与内存竞争），故上限封顶 3；CPU 推理上限为 1。
- 精度/速度取舍：--beam-size 默认 5；传 1 用贪心解码更快（约省 10%~25% 解码耗时）。
  不需要时间戳（未传 --timestamps）时自动用 without_timestamps 解码，少生成时间戳 token。
"""

import argparse
import inspect
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import emit, find_audio_files, has_ffmpeg  # noqa: E402

DEFAULT_BATCH_SIZE = 8
DEFAULT_BEAM_SIZE = 5
# 共享单模型的作业线程上限：2~3 线程实测最好，4 线程起受 GIL/内存竞争拖慢
MAX_JOB_THREADS = 3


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


def _job_thread_cap_info(device="auto"):
    """共享单模型的作业线程上限 (cap, 说明)。

    多线程不复制模型、不增加显存占用：GPU 推理由 CTranslate2 单 worker 排队串行，
    线程只负责把各音频的 CPU 预处理（解码 / VAD / 特征提取）与 GPU 推理重叠。
    实测 2~3 线程收益最好，≥4 线程受 GIL 与内存竞争拖慢；CPU 推理本身多线程，取 1。
    """
    if device == "cpu":
        return 1, "cpu（推理本身多线程，顺序批量即可）"
    if not _cuda_available():
        return 1, "未检测到可用 CUDA（ctranslate2），按顺序处理"
    cap = max(1, min(MAX_JOB_THREADS, os.cpu_count() or 1))
    return cap, "GPU 共享同一模型（显存不随并发增加），CPU 预处理与 GPU 推理可重叠"


_NVIDIA_DLL_HANDLES = []


def _ensure_nvidia_dll_paths() -> None:
    """Windows：把 pip 安装的 nvidia/*/bin（cublas / cudnn / cuda_nvrtc）加入 DLL 搜索路径。

    这些目录默认不在 PATH 上，ctranslate2 会报 "cublas64_12.dll is not found" 而回落 CPU。
    只在目录存在时补充，Linux/macOS 或未安装 nvidia pip 包时什么都不做。
    """
    if os.name != "nt":
        return
    roots = []
    try:
        import site
        roots += list(site.getsitepackages())
    except Exception:
        pass
    roots.append(str(Path(sys.prefix) / "Lib" / "site-packages"))
    dirs = []
    for root in dict.fromkeys(roots):
        nvidia_dir = Path(root) / "nvidia"
        if not nvidia_dir.is_dir():
            continue
        dirs += [str(p) for p in sorted(nvidia_dir.glob("*/bin")) if p.is_dir()]
    if not dirs:
        return
    path = os.environ.get("PATH", "")
    parts = path.split(os.pathsep) if path else []
    added = [d for d in dirs if d not in parts]
    if added:
        os.environ["PATH"] = os.pathsep.join(added) + os.pathsep + path
    add_dll = getattr(os, "add_dll_directory", None)
    if add_dll:
        for d in dirs:
            try:
                _NVIDIA_DLL_HANDLES.append(add_dll(d))  # 句柄需保持存活，否则目录会被移除
            except OSError:
                pass


def _load_local_model(model_name: str, device: str = "auto"):
    """优先 faster-whisper（不依赖系统 ffmpeg），退回 openai-whisper。"""
    _ensure_nvidia_dll_paths()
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


def _make_batched_runner(model, audio_path, language, batch_size,
                         beam_size=DEFAULT_BEAM_SIZE, without_timestamps=False):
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
    if "beam_size" in transcribe_params:
        extra["beam_size"] = int(beam_size)
    if "without_timestamps" in transcribe_params:
        extra["without_timestamps"] = bool(without_timestamps)

    def run_pass(vad):
        segments, info = pipeline.transcribe(
            str(audio_path), language=language, vad_filter=vad,
            word_timestamps=False, **extra)
        return _segment_pairs(segments), info

    return run_pass


def _faster_run(model, audio_path: Path, language, batch_size=0,
                beam_size=DEFAULT_BEAM_SIZE, without_timestamps=False):
    """faster-whisper 推理：batch_size>1 时优先批推理，不可用/失败自动回落逐段。"""
    def sequential(vad):
        segments, info = model.transcribe(
            str(audio_path), language=language, vad_filter=vad,
            word_timestamps=False, beam_size=int(beam_size),
            without_timestamps=bool(without_timestamps))
        return _segment_pairs(segments), info

    batch_size = int(batch_size or 0)
    if batch_size > 1:
        try:
            batched = _make_batched_runner(
                model, audio_path, language, batch_size,
                beam_size=beam_size, without_timestamps=without_timestamps)
        except Exception as exc:  # 版本过旧 / 不支持 / 尚未安装
            _log("批推理不可用（{0}），改用逐段模式".format(exc))
        else:
            _log("启用批推理（batch_size={0}, beam_size={1}{2}）".format(
                batch_size, int(beam_size),
                ", 无时间戳解码" if without_timestamps else ""))
            try:
                return _run_with_vad_retry(batched)
            except Exception as exc:
                # VAD 问题、旧版不支持的参数、显存不足等：统一回落逐段路径
                _log("批推理失败（{0}），改用逐段模式".format(exc))
    return _run_with_vad_retry(sequential)


class _Transcriber:
    """加载一次模型，可连续/多线程转写多个音频；GPU 不可用时整批复用 CPU 模型。

    多线程共享同一个 model：CTranslate2（num_workers=1）把并发的 GPU 推理排队执行，
    线程只把某条音频的 CPU 预处理与另一条音频的 GPU 推理重叠，显存不随线程数增长。
    """

    def __init__(self, model_name="turbo", device="auto", batch_size=0,
                 beam_size=DEFAULT_BEAM_SIZE):
        self.model_name = model_name
        self.device = device
        self.batch_size = int(batch_size or 0)
        self.beam_size = max(1, int(beam_size or DEFAULT_BEAM_SIZE))
        self._fallback_lock = threading.Lock()
        try:
            self.backend, self.model = _load_local_model(model_name, device=device)
        except Exception as exc:
            if device == "cpu" or not _is_cuda_problem(exc):
                raise
            _log("GPU 初始化失败（{0}），改用 CPU".format(exc))
            self.device = "cpu"
            self.backend, self.model = _load_local_model(model_name, device="cpu")

    def _faster_args(self, timestamps):
        return {"batch_size": self.batch_size, "beam_size": self.beam_size,
                "without_timestamps": not timestamps}

    def run(self, audio_path: Path, language=None, timestamps=True):
        if self.backend == "faster":
            try:
                pairs, _ = _faster_run(self.model, audio_path, language,
                                       **self._faster_args(timestamps))
            except Exception as exc:
                if not _is_cuda_problem(exc):
                    raise
                # 有 N 卡但没装 CUDA 运行库时会失败，退回 CPU（多线程下只切换一次）
                with self._fallback_lock:
                    if self.device != "cpu":
                        _log("GPU 推理不可用（{0}），改用 CPU 重试".format(exc))
                        self.device = "cpu"
                        self.backend, self.model = _load_local_model(self.model_name, device="cpu")
                if self.backend != "faster":
                    return self._run_whisper(audio_path, language)
                pairs, _ = _faster_run(self.model, audio_path, language,
                                       **self._faster_args(timestamps))

            full_text = " ".join(text.strip() for _, text in pairs)
            return full_text, pairs

        return self._run_whisper(audio_path, language)

    def _run_whisper(self, audio_path, language):
        result = self.model.transcribe(str(audio_path), language=language)
        pairs = [(seg.get("start", 0.0), seg.get("text", "")) for seg in result.get("segments", [])]
        return result.get("text", ""), pairs


def transcribe_local(audio_path: Path, model_name="turbo", language=None, timestamps=True,
                     device="auto", batch_size=0, beam_size=DEFAULT_BEAM_SIZE):
    transcriber = _Transcriber(model_name, device=device, batch_size=batch_size,
                               beam_size=beam_size)
    return transcriber.run(audio_path, language=language, timestamps=timestamps)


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
        full_text, pairs = transcriber.run(audio_path, language=language, timestamps=timestamps)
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
               timestamps=False, device="auto", batch_size=0, beam_size=DEFAULT_BEAM_SIZE):
    audio_files = find_audio_files(input_dir)
    if not audio_files:
        return {"success": False, "error": "目录中没有音频文件: " + str(input_dir),
                "hint": "先执行 download.py --audio 获取音频"}

    audio_path = audio_files[0]
    try:
        transcriber = _Transcriber(model, device=device, batch_size=batch_size,
                                   beam_size=beam_size)
    except Exception as exc:
        return {"success": False, "error": str(exc)}
    return _transcribe_file(audio_path, output_path, transcriber,
                            language=language, timestamps=timestamps, batch_size=batch_size)


def _job_result(spec, transcriber, language, timestamps, batch_size):
    result = _transcribe_file(Path(spec["audio"]), spec["output"], transcriber,
                              language=language, timestamps=timestamps, batch_size=batch_size)
    result["index"] = spec["index"]
    result["input_dir"] = spec["input_dir"]
    return result


def _run_jobs_single(specs, transcriber, language, timestamps, batch_size):
    return [_job_result(spec, transcriber, language, timestamps, batch_size) for spec in specs]


def _run_jobs_threaded(specs, transcriber, language, timestamps, batch_size, workers):
    """多线程共享同一个已加载模型；结果按输入顺序返回。"""
    def run_one(spec):
        return _job_result(spec, transcriber, language, timestamps, batch_size)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(run_one, specs))
    results.sort(key=lambda r: r.get("index", 0))
    return results


def transcribe_many(jobs, model="turbo", language=None, timestamps=False,
                    device="auto", batch_size=0, workers=0, beam_size=DEFAULT_BEAM_SIZE):
    """批量转写多个 (input_dir, output_path)。

    workers: 0=自动（默认，GPU 下用满上限）；1=顺序处理；2+=并发作业线程。
    所有作业共享同一个已加载模型：GPU 推理排队串行、显存不翻倍，线程只用来把
    各音频的 CPU 预处理（解码 / VAD / 特征提取）与 GPU 推理重叠。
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
    beam_size = max(1, int(beam_size or DEFAULT_BEAM_SIZE))
    try:
        transcriber = _Transcriber(model, device=device, batch_size=batch_size,
                                   beam_size=beam_size)
    except Exception as exc:
        return {"success": False, "error": str(exc)}

    if transcriber.device == "cpu":
        cap, cap_note = 1, "CPU 推理（模型本身多线程，按顺序批量处理）"
    else:
        cap, cap_note = _job_thread_cap_info(device=device)
    cap = max(1, min(cap, len(specs)))
    requested = int(workers or 0)
    if requested <= 0:
        chosen = cap
    else:
        chosen = min(requested, cap)
        if requested > chosen:
            _log("请求 --workers {0}，按上限 {1}（{2}）限制为 {3}".format(
                requested, cap, cap_note, chosen))

    if chosen <= 1:
        _log("批量转写 {0} 个音频：顺序处理（模型只加载一次，上限 {1}：{2}）".format(
            len(specs), cap, cap_note))
        results = _run_jobs_single(specs, transcriber, language, timestamps, batch_size)
        mode = "local"
    else:
        _log("批量转写 {0} 个音频：{1} 个并发线程（共享同一模型，{2}）".format(
            len(specs), chosen, cap_note))
        results = _run_jobs_threaded(specs, transcriber, language, timestamps,
                                     batch_size, chosen)
        mode = "parallel"

    return {
        "success": all(r.get("success") for r in results),
        "mode": mode,
        "workers": chosen,
        "max_workers": cap,
        "batch_size": batch_size,
        "beam_size": beam_size,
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
    parser.add_argument("--beam-size", type=int, default=DEFAULT_BEAM_SIZE,
                        help="解码 beam 大小（默认 {0}；1=贪心解码更快，精度略降）".format(
                            DEFAULT_BEAM_SIZE))
    parser.add_argument("--workers", type=int, default=0,
                        help="多个音频时的并发作业线程数：0=自动（默认，GPU 下取上限），"
                             "1=顺序，2+=并发线程（共享同一模型，显存不随并发增加；上限 {0}）".format(
                                 MAX_JOB_THREADS))

    args = parser.parse_args()

    if len(args.input_dir) != len(args.output):
        emit({"success": False,
              "error": "--input-dir 与 --output 数量不一致：{0} vs {1}".format(
                  len(args.input_dir), len(args.output))})
        sys.exit(1)

    batch_size = max(0, int(args.batch_size))
    beam_size = max(1, int(args.beam_size))

    if len(args.input_dir) == 1:
        result = transcribe(
            input_dir=args.input_dir[0],
            output_path=args.output[0],
            model=args.model,
            language=args.language,
            timestamps=args.timestamps,
            device=args.device,
            batch_size=batch_size,
            beam_size=beam_size,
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
            beam_size=beam_size,
        )
    emit(result)
    sys.exit(0 if result.get("success") else 1)


if __name__ == "__main__":
    main()
