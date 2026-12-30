#!/usr/bin/env python3
"""用 ffmpeg 从视频中抽取带时间戳的关键帧，供画面分析。

两种策略：
  dual     （默认）双轨：锚点保底覆盖 + 场景变化点补充
  uniform  等间隔采样（旧行为，与画面内容无关）

dual 的三个旋钮：
  --scene-threshold  召回：画面变化多少算一次状态转移（调低更敏感）
  --coverage-share   覆盖：预算里留给保底锚点的比例
  --max-gap          期望的最大空档秒数（0 = 由预算与 coverage-share 自动决定）

输出：
  frames/frame_0001.jpg ...
  frames/frames.json  （每帧路径、时间戳、触发原因、覆盖指标）
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import ensure_ffmpeg_on_path  # noqa: E402

ensure_ffmpeg_on_path()

SCENE_SCALE_WIDTH = 160   # 算场景分时先降分辨率：抑制编码噪声，顺带提速
STATE_SAMPLE_SIZE = 64    # 状态归并时的灰度采样边长（MAE 在 64x64 上算）
MIN_SHOT_SECONDS = 2.5    # 一次切换在时间上的最短间隔，抑制转场刷分


def run(command):
    return subprocess.run(command, capture_output=True, text=True, check=True)


def probe_duration(video: Path, ffprobe: str) -> float:
    result = run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                  "-of", "default=noprint_wrappers=1:nokey=1", str(video)])
    return float((result.stdout or "").strip())


# ---------------------------------------------------------------- 轨道一：场景

def scene_curve(video: Path, ffmpeg: str) -> list:
    """整片解码一遍，拿到逐帧 scene 分数曲线 [(t, score), ...]。

    ffmpeg 的 scene 分数是相邻帧 SAD 归一化到 0~1；这里先缩到窄图再算，
    以减少压缩噪声造成的假峰值。分数用 metadata=print:file=- 打到 stdout，
    避免滤镜参数里出现文件路径带来的转义问题。
    """
    vf = ("scale={0}:-2,select='gte(scene,0)',"
          "metadata=print:file=-").format(SCENE_SCALE_WIDTH)
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", "-loglevel", "error",
         "-i", str(video), "-an", "-vf", vf, "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace")

    curve, current = [], None
    for line in (result.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("frame:"):
            match = re.search(r"pts_time:([-0-9.]+)", line)
            current = float(match.group(1)) if match else None
        elif line.startswith("lavfi.scene_score=") and current is not None:
            try:
                curve.append((current, float(line.split("=", 1)[1])))
            except ValueError:
                pass
            current = None
    return curve


def pick_change_points(curve: list, threshold: float, min_shot: float) -> list:
    """分数超阈值的帧 → 变化点。同一段连续触发只保留第一帧（新状态首帧）。

    取窗口内"第一个越过阈值"的帧，而不是峰值帧：峰值帧往往是转场半途的
    混合画面，可读性最差。
    """
    points, last_kept = [], None
    for seconds, score in curve:
        if score < threshold:
            continue
        if last_kept is not None and seconds - last_kept < min_shot:
            continue
        points.append({"t": round(seconds, 2), "score": round(score, 4)})
        last_kept = seconds
    return points


# ---------------------------------------------------------------- 状态归并

def _gray(video: Path, seconds: float, ffmpeg: str, size: int):
    """取指定时间点的一帧，缩成 size×size 灰度原始字节（纯 bytes，不依赖 numpy）。"""
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", "{0:.3f}".format(seconds),
         "-i", str(video), "-frames:v", "1",
         "-vf", "scale={0}:{0}:flags=area,format=gray".format(size),
         "-f", "rawvideo", "-"],
        capture_output=True)
    data = result.stdout or b""
    if len(data) != size * size:
        return None
    return bytes(data)


def _mae(first: bytes, second: bytes) -> float:
    """两张同尺寸灰度图的平均绝对误差（0~255）。"""
    return sum(abs(a - b) for a, b in zip(first, second)) / len(first)


def merge_states(video: Path, points: list, ffmpeg: str, threshold: float) -> tuple:
    """把"其实没变"的相邻变化点合并成一个状态，只留代表帧。

    判据是 64×64 灰度图的平均绝对误差（MAE/255）。像素级 SAD 对光标移动、
    编码噪声过敏；先降采样再算 MAE，能把这类微扰压到阈值以下，同时保留
    "换了一页"这种整页差异。
    """
    kept, merged = [], 0
    previous = None
    for point in points:
        image = _gray(video, point["t"], ffmpeg, STATE_SAMPLE_SIZE)
        if image is None:
            merged += 1
            continue
        if previous is not None:
            mae = _mae(image, previous) / 255.0
            point["state_delta"] = round(mae, 5)
            if mae < threshold:
                merged += 1
                continue
        kept.append(point)
        previous = image
    return kept, merged


# ---------------------------------------------------------------- 轨道二：覆盖

def stratified_select(states: list, duration: float, budget: int,
                      coverage_share: float, max_gap: float = 0.0) -> tuple:
    """分层采样：先把时间轴切成 K 个格子保底，再在每格内挑最强变化点。

    为什么不是"全局按分数择优"：屏幕滚动、表格翻动这类持续高 SAD 的片段，
    分数远高于"翻页"（全局运动 >> 内容替换）。全局排序会让某一个片段吃掉
    全部预算，把别处的真实变化点挤掉。按格子分配保证任何片段最多占自己
    那一格的名额。

    返回 (选中点, 格子数 K, 格子宽度)。锚点间距 = 格子宽度，所以最坏空档
    有上界 K 决定，与变化点多少无关。
    """
    if max_gap > 0:
        K = max(2, min(budget, int(duration / max_gap) + 1))
    else:
        K = max(2, min(budget, int(round(budget * coverage_share))))
    cell = duration / K
    bins = [{"anchor": (i * cell) + cell / 2, "picks": []} for i in range(K)]

    for point in states:
        bins[min(K - 1, int(point["t"] / cell))]["picks"].append(point)
    for item in bins:
        item["picks"].sort(key=lambda p: p["score"], reverse=True)

    selected = [{"t": round(item["anchor"], 2), "score": 0.0, "trigger": "anchor"}
                for item in bins]

    # 余量按"格内最强变化"分配，每格至多一个变化点
    extra = budget - len(selected)
    if extra > 0:
        ranked = sorted((b for b in bins if b["picks"]),
                        key=lambda b: b["picks"][0]["score"], reverse=True)
        for item in ranked[:extra]:
            point = item["picks"][0]
            if abs(point["t"] - item["anchor"]) < 2.0:   # 与锚点重合就不重复取
                continue
            selected.append({"t": point["t"], "score": point["score"],
                             "trigger": "scene",
                             "state_delta": point.get("state_delta")})
    selected.sort(key=lambda p: p["t"])
    return selected, K, cell


def compute_coverage(times: list, duration: float) -> dict:
    """覆盖指标。只报事实，不报"覆盖率"这种容易被误读的合成指标：
    真正有意义的两个数是"最坏空档"和"它相对于均匀基准是更好还是更差"。

    空档统计覆盖整条时间轴：头部（0 → 首帧）、相邻帧之间、尾部（末帧 → 片尾）。
    """
    times = sorted(times or [])
    if not times:
        whole = round(duration, 2)
        return {"max_gap_seconds": whole, "mean_gap_seconds": whole,
                "p95_gap_seconds": whole, "head_gap_seconds": whole,
                "tail_gap_seconds": whole}
    head = max(0.0, times[0])
    tail = max(0.0, duration - times[-1])
    inner = [times[i + 1] - times[i] for i in range(len(times) - 1)]
    gaps = [head] + inner + [tail]
    ordered = sorted(gaps)
    return {
        "max_gap_seconds": round(max(gaps), 2),
        "mean_gap_seconds": round(sum(gaps) / len(gaps), 2),
        "p95_gap_seconds": round(ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))], 2),
        "head_gap_seconds": round(head, 2),
        "tail_gap_seconds": round(tail, 2),
    }


# ---------------------------------------------------------------- 落盘

def extract_one(video: Path, seconds: float, target: Path, ffmpeg: str, max_width: int):
    """精确取单帧，返回实际取到的时间点；取不到返回 None。

    -ss 放在 -i 之前是现代 ffmpeg 的精确寻帧，不会偏到关键帧。
    容器时长常大于最后一帧的时间（VFR 尤其明显），所以按 0/0.5/2/5/15 秒
    逐级往前退；否则片尾会静默产出 0 字节文件，而 ffmpeg 的退出码仍是 0。
    """
    for backoff in (0.0, 0.5, 2.0, 5.0, 15.0):
        moment = max(0.0, seconds - backoff)
        try:
            run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                 "-ss", "{0:.3f}".format(moment), "-i", str(video),
                 "-frames:v", "1", "-vf", "scale=w='min({0},iw)':h=-2".format(max_width),
                 "-q:v", "3", str(target)])
        except subprocess.CalledProcessError:
            target.unlink(missing_ok=True)
            continue
        if target.exists() and target.stat().st_size > 0:
            return round(moment, 2)
        target.unlink(missing_ok=True)
    return None


def _label(seconds: float) -> str:
    total = int(round(float(seconds or 0)))
    return "{h:02d}:{m:02d}:{s:02d}".format(
        h=total // 3600, m=total % 3600 // 60, s=total % 60)


def _clean(output_dir: Path):
    for old in output_dir.glob("frame_*.jpg"):
        old.unlink()
    stale = output_dir / "frames.json"
    if stale.exists():
        stale.unlink()


def _uniform(video: Path, output_dir: Path, interval: float, max_frames: int,
             max_width: int, duration: float, ffmpeg: str) -> dict:
    """旧行为：等间隔重采样。保留作对照与回退。"""
    effective_interval = max(interval, duration / max_frames)
    pattern = output_dir / "frame_%04d.jpg"
    vf = "fps=1/{0:.6f},scale=w='min({1},iw)':h=-2".format(effective_interval, max_width)
    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(video),
         "-vf", vf, "-frames:v", str(max_frames), "-q:v", "3", str(pattern)])

    frames = []
    for index, image in enumerate(sorted(output_dir.glob("frame_*.jpg"))):
        seconds = min(round(index * effective_interval, 2), duration)
        frames.append({
            "file": str(image.resolve()),
            "timestamp_seconds": seconds,
            "timestamp": _label(seconds),
            "trigger": "grid",
        })
    return {
        "strategy": "uniform",
        "effective_interval_seconds": round(effective_interval, 2),
        "frames": frames,
    }


def _thin(points: list, budget: int) -> tuple:
    """超出预算时优先砍掉分数最低的变化点，锚点一个不动。"""
    if len(points) <= budget:
        return points, 0
    anchors = [p for p in points if p["trigger"] == "anchor"]
    scenes = sorted((p for p in points if p["trigger"] != "anchor"),
                    key=lambda p: p["score"], reverse=True)
    room = max(0, budget - len(anchors))
    return sorted(anchors + scenes[:room], key=lambda p: p["t"]), len(scenes) - room


def extract_frames(video: Path, output_dir: Path, interval: float = 30.0,
                   max_frames: int = 24, max_width: int = 1280,
                   strategy: str = "dual", scene_threshold: float = 0.22,
                   state_threshold: float = 0.025, max_gap: float = 0.0,
                   min_shot: float = MIN_SHOT_SECONDS,
                   coverage_share: float = 0.5) -> dict:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError(
            "抽帧需要 ffmpeg 与 ffprobe。请安装并确保二者在 PATH 中"
            "（或设置 CONTENT_DIGEST_FFMPEG_DIR）；也可以跳过抽帧，"
            "仅基于字幕或转写作答并说明限制")
    if not video.is_file():
        raise FileNotFoundError("找不到视频文件: " + str(video))
    if interval <= 0 or max_frames < 1 or max_width < 1:
        raise ValueError("interval、max_frames、max_width 必须为正数")
    if strategy not in ("dual", "uniform"):
        raise ValueError("strategy 只能是 dual 或 uniform")

    duration = probe_duration(video, ffprobe)
    if duration <= 0:
        raise RuntimeError("无法读取视频时长，文件可能损坏")

    output_dir.mkdir(parents=True, exist_ok=True)
    _clean(output_dir)

    notes = []
    if strategy == "uniform":
        result = _uniform(video, output_dir, interval, max_frames, max_width,
                          duration, ffmpeg)
    else:
        # 轨道一：找画面状态变化点，并合并假变化
        curve = scene_curve(video, ffmpeg)
        if not curve:
            notes.append("scene 分数曲线为空，退化为纯锚点覆盖")
        candidates = pick_change_points(curve, scene_threshold, min_shot)
        states, merged = merge_states(video, candidates, ffmpeg, state_threshold)

        # 轨道二：分层——每格一个锚点保底，余量按格内最强变化分配
        budget = max(2, max_frames)
        selected, bins, cell = stratified_select(states, duration, budget,
                                                 coverage_share, max_gap)
        selected, dropped = _thin(selected, budget)

        # 轨道二：落盘
        frames, missing, written = [], [], 0
        for point in selected:
            probe = output_dir / "probe.jpg"
            actual = extract_one(video, point["t"], probe, ffmpeg, max_width)
            if actual is None:
                missing.append(round(point["t"], 2))
                continue
            written += 1
            target = output_dir / ("frame_%04d.jpg" % written)
            probe.replace(target)
            frames.append({
                "file": str(target.resolve()),
                # 记录实际取到的时刻，而不是计划时刻：退让过的帧若仍标记原时间，
                # 会把画面结论错配到错误的字幕段落上
                "timestamp_seconds": actual,
                "timestamp": _label(actual),
                "planned_seconds": point["t"],
                "trigger": point.get("trigger", "scene"),
                "scene_score": point.get("score"),
                "state_delta": point.get("state_delta"),
            })
        if missing:
            notes.append("%d 个时间点无法解码取帧：%s" % (len(missing), missing))

        times = [f["timestamp_seconds"] for f in frames]
        gaps = [{"from": times[i], "to": times[i + 1],
                 "seconds": round(times[i + 1] - times[i], 2)}
                for i in range(len(times) - 1)
                if times[i + 1] - times[i] > cell * 1.05]
        result = {
            "strategy": "dual",
            "frames": frames,
            "coverage": compute_coverage(times, duration),
            "anchor_cell_seconds": round(cell, 2),
            "anchor_bins": bins,
            "gaps_over_cell": gaps,
            "scene": {
                "threshold": scene_threshold,
                "min_shot_seconds": min_shot,
                "curve_points": len(curve),
                "candidates": len(candidates),
                "states_after_merge": len(states),
                "merged_as_same_state": merged,
                "state_threshold_mae": state_threshold,
                "selected": sum(1 for f in frames if f["trigger"] == "scene"),
                "dropped_by_budget": dropped,
            },
        }

    frames = result.pop("frames")
    if strategy == "dual":
        if dropped:
            notes.append("%d 个变化点因预算不足被舍弃（锚点全部保留）" % dropped)
        worst = result.get("coverage", {}).get("max_gap_seconds", 0)
        if worst > cell * 1.05:
            notes.append("存在超过锚点间距的空档 %.0fs（锚点间距 %.0fs），"
                         "通常是该时段无法解码取帧" % (worst, cell))
    result.setdefault("effective_interval_seconds", round(duration / max(1, len(frames)), 2))
    result.update({
        "success": True,
        "source_video": str(video.resolve()),
        "duration_seconds": round(duration, 2),
        "requested_interval_seconds": interval,
        "frame_count": len(frames),
        "frames": frames,
        "warnings": notes,
    })
    (output_dir / "frames.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description="用 ffmpeg 抽取带时间戳的关键帧")
    parser.add_argument("--input", required=True, help="本地视频文件路径")
    parser.add_argument("--output-dir", required=True, help="关键帧输出目录")
    parser.add_argument("--strategy", choices=["dual", "uniform"], default="dual",
                        help="dual=场景变化点+补空档（默认）；uniform=等间隔（旧行为）")
    parser.add_argument("--interval", type=float, default=30.0,
                        help="uniform 的采样间隔；dual 下忽略")
    parser.add_argument("--max-frames", type=int, default=24, help="帧数预算上限")
    parser.add_argument("--max-width", type=int, default=1280, help="图片最大宽度")
    parser.add_argument("--scene-threshold", type=float, default=0.22,
                        help="场景分阈值 0~1。课件 0.20~0.30，实拍 0.35~0.45")
    parser.add_argument("--state-threshold", type=float, default=0.025,
                        help="状态归并的 MAE 阈值，低于它视为同一状态")
    parser.add_argument("--max-gap", type=float, default=0.0,
                        help="期望的最大空档秒数，0=按预算/比例自动；受预算上限约束，"
                             "且设定后格子吃满预算，不再分配场景变化点")
    parser.add_argument("--min-shot", type=float, default=MIN_SHOT_SECONDS,
                        help="两次切换的最短间隔，抑制转场重复触发")
    parser.add_argument("--coverage-share", type=float, default=0.5,
                        help="预算中留给保底锚点的比例（0~1，默认 0.5）")
    args = parser.parse_args()
    try:
        manifest = extract_frames(
            Path(args.input), Path(args.output_dir), args.interval, args.max_frames,
            args.max_width, args.strategy, args.scene_threshold,
            args.state_threshold, args.max_gap, args.min_shot, args.coverage_share)
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    except Exception as exc:  # noqa: BLE001 - 统一输出结构化错误（含依赖缺失等意外异常）
        print(json.dumps({"success": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
            print(str(exc.stderr).strip(), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
