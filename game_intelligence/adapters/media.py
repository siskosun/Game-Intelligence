"""Read a local recording through an inherited file descriptor, never a URL."""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import _receipt, save_json


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(part)
    return digest.hexdigest()


def extract_frames(payload: dict, output_dir: Path) -> dict:
    path = Path(str(payload.get("path", ""))).expanduser()
    if not path.is_file():
        raise ValueError("录屏适配器只接受明确指定的本地文件；网页端先导入录屏")
    before = path.stat()
    if before.st_size > 512 * 1024 * 1024:
        raise ValueError("命令行录屏检查上限为 512 MiB；请先截取研究片段")
    with path.open("rb") as stream:
        head = stream.read(16)
    if not (head[4:8] == b"ftyp" or head[:4] == b"\x1aE\xdf\xa3" or (head[:4] == b"RIFF" and head[8:12] == b"AVI ")):
        raise ValueError("仅接受有可识别容器头的 MP4/MOV、WebM/MKV 或 AVI，拒绝播放列表和网络流")
    interval = payload.get("interval_seconds", 2)
    max_frames = payload.get("max_frames", 8)
    if type(interval) not in {int, float} or not math.isfinite(interval) or not 0.1 <= interval <= 60:
        raise ValueError("interval_seconds 范围为 0.1–60")
    if type(max_frames) is not int or not 1 <= max_frames <= 20:
        raise ValueError("max_frames 范围为 1–20")
    probe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    try:
        version = subprocess.run([ffmpeg, "-version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=3, shell=False, check=False).stdout.decode("utf-8", errors="replace").splitlines()[0][:250]
    except (subprocess.TimeoutExpired, IndexError):
        version = "unknown"
    original_name = Path(str(payload.get("name", path.name))).name
    input_hash = _hash_file(path)
    # The fd protocol can seek within this one inherited regular file. No file,
    # HTTP, TCP, concat or playlist protocol is available to the demuxer.
    probe_command = [probe, "-v", "error", "-protocol_whitelist", "fd", "-show_entries", "format=format_name,duration,size:stream=index,codec_name,codec_type,width,height,avg_frame_rate,duration", "-of", "json", "-i", "fd:"]
    with path.open("rb") as source:
        try:
            inspected = subprocess.run(probe_command, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15, shell=False, check=False)
        except subprocess.TimeoutExpired:
            return _receipt("failed", "媒体探测超过 15 秒。", limitations=["未取得有效媒体信息。"])
    if inspected.returncode or len(inspected.stdout) > 1024 * 1024:
        return _receipt("failed", "ffprobe 无法读取媒体。", output={"exit_code": inspected.returncode, "stderr": inspected.stderr.decode("utf-8", errors="replace")[:2000]}, limitations=["请确认 FFmpeg 支持 fd 协议以及此文件编码；不会退回网络或不受限文件协议。"])
    try:
        metadata = json.loads(inspected.stdout)
    except ValueError:
        return _receipt("failed", "媒体探测没有返回有效 JSON。")
    videos = [stream for stream in metadata.get("streams", []) if stream.get("codec_type") == "video"]
    if not videos:
        return _receipt("failed", "文件中没有可用视频流。", output=metadata)
    video = videos[0]
    if not 1 <= video.get("width", 0) <= 8192 or not 1 <= video.get("height", 0) <= 8192:
        return _receipt("failed", "视频尺寸超出 8192 像素读取预算。", output=metadata)
    filtergraph = f"select=isnan(prev_selected_t)+gte(t-prev_selected_t\\,{float(interval):.6f}),scale=1280:720:force_original_aspect_ratio=decrease,showinfo"
    command = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "info", "-threads", "1", "-filter_threads", "1", "-protocol_whitelist", "fd", "-copyts", "-i", "fd:", "-map", "0:v:0", "-an", "-sn", "-dn", "-vf", filtergraph, "-fps_mode", "passthrough", "-frames:v", str(max_frames), "-threads", "1", str(output_dir.resolve() / "frame-%03d.png")]
    log_path = output_dir / "ffmpeg.log"
    started = time.monotonic()
    stopped = ""
    with path.open("rb") as source, log_path.open("wb") as log:
        process = subprocess.Popen(command, stdin=source, stdout=subprocess.DEVNULL, stderr=log, shell=False)
        while process.poll() is None:
            if time.monotonic() - started > 60:
                stopped = "抽帧超过 60 秒时间预算。"
            elif log_path.stat().st_size > 1024 * 1024:
                stopped = "抽帧日志超过 1 MiB 预算。"
            elif sum(file.stat().st_size for file in output_dir.glob("frame-*.png")) > 64 * 1024 * 1024:
                stopped = "抽帧产物超过 64 MiB 预算。"
            if stopped:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
                break
            time.sleep(0.1)
    with log_path.open("rb") as stream:
        log_text = stream.read(1024 * 1024).decode("utf-8", errors="replace")
    timestamps = [float(value) for value in re.findall(r"\bn:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([-+\deE.]+)", log_text)]
    files = sorted(output_dir.glob("frame-*.png"))[:max_frames]
    frames = []
    evidence = []
    for index, frame in enumerate(files):
        timestamp = timestamps[index] if index < len(timestamps) else None
        detail = {"index": index, "file": frame.name, "timestamp_seconds": timestamp, "sha256": _hash_file(frame), "bytes": frame.stat().st_size}
        frames.append(detail)
        evidence.append({"title": f"录屏帧 · {original_name} · {timestamp if timestamp is not None else '未知'}秒", "kind": "artifact", "content": json.dumps(detail, ensure_ascii=False), "locator": f"{original_name}#t={timestamp}", "source_uri": payload.get("source_uri", ""), "metadata": {"artifact_path": str(frame.resolve()), "artifact_sha256": detail["sha256"], "media_type": "image/png", "input_sha256": input_hash, "timestamp_seconds": timestamp, "target_executed": False}})
    after = path.stat()
    unchanged = before.st_size == after.st_size and before.st_mtime_ns == after.st_mtime_ns
    status = "succeeded" if process.returncode == 0 and files and all(frame["timestamp_seconds"] is not None for frame in frames) and unchanged and not stopped else "failed"
    result = {"provider": "video", "ffmpeg_version": version, "input_name": original_name, "input_sha256": input_hash, "input_bytes": before.st_size, "source_unchanged": unchanged, "media": metadata, "sampling": {"interval_seconds": interval, "max_frames": max_frames, "method": "select first frame then next source presentation timestamp at least interval later", "timestamp_basis": "source presentation timestamps with copyts; not wall-clock time"}, "frames": frames, "exit_code": process.returncode, "target_executed": False, "elapsed_ms": round((time.monotonic() - started) * 1000)}
    if status == "failed":
        result["error"] = stopped or ("输入文件在分析过程中发生改变。" if not unchanged else "抽帧或时间戳记录不完整。")
        result["log_tail"] = log_text[-2000:]
    out = output_dir / "video.json"
    save_json(out, result)
    evidence.insert(0, {"title": f"录屏时间线 · {original_name}", "kind": "trace", "content": json.dumps(result, ensure_ascii=False, indent=2), "locator": "video.json#/frames", "source_uri": payload.get("source_uri", ""), "metadata": {"artifact_path": str(out.resolve()), "input_sha256": input_hash, "target_executed": False, "provider": "video"}})
    return _receipt(status, f"提取 {len(frames)} 帧并保存原始时间戳与哈希。" + result.get("error", ""), evidence=evidence, output=result, limitations=["从用户录屏取样，没有执行目标游戏或调用视觉模型。", "抽样间隔之间的变化未观察；不能由抽帧推定完整规则或服务端逻辑。", "时间戳是视频呈现时间，不是游戏内部时钟或真实世界时间。"])
