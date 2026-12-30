"""FFmpeg-powered video, audio, waveform video, frame extraction, and animated image converter."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .utils import (
    find_binary,
    get_subprocess_creationflags,
    get_subprocess_startupinfo,
    unique_output_path,
)

ProgressCallback = Callable[[int, str], None]

VIDEO_COMPRESS_EXTS = {
    "mp4", "hevc", "av1", "mkv", "webm", "avi", "mov", "flv", "f4v", "wmv",
    "m4v", "mpeg", "mpg", "ts", "mts", "m2ts", "3gp", "3g2", "ogv", "vob", "asf",
}
AUDIO_COMPRESS_EXTS = {
    "mp3", "aac", "m4a", "m4r", "m4b", "ogg", "oga", "opus", "wma", "mp2", "ac3", "eac3",
}
VIDEO_OUTPUT_CONTAINERS = {
    "mp4", "hevc", "av1", "prores", "mkv", "webm", "avi", "mov", "flv", "f4v",
    "wmv", "m4v", "mpeg", "mpg", "ts", "mts", "m2ts", "3gp", "3g2", "ogv",
    "vob", "asf", "mxf", "nut", "dv", "ivf", "y4m", "swf",
}


class ConversionCancelled(Exception):
    """Raised when user cancels an in-progress conversion."""


def probe_media_info(path: Path) -> Dict[str, object]:
    """Use ffprobe to inspect duration, video/audio stream presence, and resolution."""
    info: Dict[str, object] = {
        "duration": None,
        "has_audio": False,
        "has_video": False,
        "width": 0,
        "height": 0,
    }
    ffprobe = find_binary("ffprobe")
    if not ffprobe:
        return info
    cmd = [
        ffprobe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=get_subprocess_startupinfo(),
            creationflags=get_subprocess_creationflags(),
            timeout=20,
        )
        if res.returncode != 0:
            return info
        data = json.loads(res.stdout)
        dur = data.get("format", {}).get("duration")
        if dur is not None:
            val = float(dur)
            if val > 0:
                info["duration"] = val
        for st in data.get("streams", []):
            ctype = st.get("codec_type")
            if ctype == "audio":
                info["has_audio"] = True
            elif ctype == "video":
                # Ignore attached cover art (mjpeg/png album art inside mp3/flac)
                disp = st.get("disposition") or {}
                if not disp.get("attached_pic"):
                    info["has_video"] = True
                    if not info["width"]:
                        info["width"] = int(st.get("width") or 0)
                        info["height"] = int(st.get("height") or 0)
            if info["duration"] is None and st.get("duration") is not None:
                try:
                    val = float(st["duration"])
                    if val > 0:
                        info["duration"] = val
                except ValueError:
                    pass
    except Exception:
        pass
    return info


def probe_duration(path: Path) -> Optional[float]:
    dur = probe_media_info(path).get("duration")
    return float(dur) if isinstance(dur, (int, float)) else None


def _build_ffmpeg_args(target_ext: str) -> tuple[List[str], str, str]:
    """Return (codec_and_format_args, actual_file_extension, stem_suffix)."""
    ext = target_ext.lower().lstrip(".")

    # --- Audio targets ---
    if ext == "mp3":
        return ["-vn", "-c:a", "libmp3lame", "-q:a", "2"], "mp3", ""
    if ext == "wav":
        return ["-vn", "-c:a", "pcm_s16le"], "wav", ""
    if ext == "flac":
        return ["-vn", "-c:a", "flac", "-compression_level", "5"], "flac", ""
    if ext == "ogg":
        return ["-vn", "-c:a", "libvorbis", "-q:a", "5"], "ogg", ""
    if ext == "oga":
        return ["-vn", "-f", "ogg", "-c:a", "libvorbis", "-q:a", "5"], "oga", ""
    if ext == "opus":
        return ["-vn", "-c:a", "libopus", "-b:a", "160k"], "opus", ""
    if ext == "aac":
        return ["-vn", "-c:a", "aac", "-b:a", "192k"], "aac", ""
    if ext == "m4a":
        return ["-vn", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"], "m4a", ""
    if ext == "m4r":
        return ["-vn", "-f", "ipod", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"], "m4r", ""
    if ext == "m4b":
        return ["-vn", "-f", "ipod", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"], "m4b", ""
    if ext == "alac":
        return ["-vn", "-c:a", "alac", "-movflags", "+faststart"], "m4a", "_alac"
    if ext == "wma":
        return ["-vn", "-c:a", "wmav2", "-b:a", "192k"], "wma", ""
    if ext in ("aiff", "aif"):
        return ["-vn", "-c:a", "pcm_s16be"], "aiff", ""
    if ext == "aifc":
        return ["-vn", "-f", "aiff", "-c:a", "pcm_s16be"], "aifc", ""
    if ext == "mp2":
        return ["-vn", "-c:a", "mp2", "-b:a", "192k"], "mp2", ""
    if ext == "ac3":
        return ["-vn", "-c:a", "ac3", "-b:a", "384k"], "ac3", ""
    if ext == "eac3":
        return ["-vn", "-c:a", "eac3", "-b:a", "384k"], "eac3", ""
    if ext == "dts":
        return ["-vn", "-strict", "-2", "-c:a", "dca", "-b:a", "768k"], "dts", ""
    if ext == "amr":
        return ["-vn", "-c:a", "libopencore_amrnb", "-ar", "8000", "-ac", "1", "-b:a", "12.2k"], "amr", ""
    if ext == "awb":
        return ["-vn", "-f", "amr", "-c:a", "libvo_amrwbenc", "-ar", "16000", "-ac", "1", "-b:a", "23.85k"], "awb", ""
    if ext == "gsm":
        return ["-vn", "-c:a", "libgsm", "-ar", "8000", "-ac", "1", "-b:a", "13k"], "gsm", ""
    if ext == "spx":
        return ["-vn", "-f", "ogg", "-c:a", "libspeex", "-ar", "16000"], "spx", ""
    if ext == "tta":
        return ["-vn", "-c:a", "tta"], "tta", ""
    if ext == "mka":
        return ["-vn", "-c:a", "libopus", "-b:a", "160k"], "mka", ""
    if ext == "caf":
        return ["-vn", "-c:a", "pcm_s16be"], "caf", ""
    if ext == "au":
        return ["-vn", "-c:a", "pcm_s16be"], "au", ""
    if ext == "snd":
        return ["-vn", "-f", "au", "-c:a", "pcm_s16be"], "snd", ""
    if ext == "w64":
        return ["-vn", "-f", "w64", "-c:a", "pcm_s16le"], "w64", ""
    if ext == "voc":
        return ["-vn", "-f", "voc", "-c:a", "pcm_s16le"], "voc", ""
    if ext == "sbc":
        return ["-vn", "-c:a", "sbc", "-ar", "44100"], "sbc", ""
    if ext == "wv":
        return ["-vn", "-c:a", "wavpack"], "wv", ""

    # --- Animated image targets from video ---
    if ext == "gif":
        vf = "fps=15,scale='min(720,iw)':-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"
        return ["-an", "-filter_complex", vf], "gif", ""
    if ext == "webp":
        return [
            "-an", "-vcodec", "libwebp",
            "-filter:v", "fps=15,scale='min(720,iw)':-1:flags=lanczos",
            "-lossless", "0", "-compression_level", "4", "-q:v", "75", "-loop", "0",
        ], "webp", ""
    if ext == "apng":
        return [
            "-an", "-f", "apng", "-plays", "0",
            "-filter:v", "fps=15,scale='min(720,iw)':-1:flags=lanczos",
        ], "apng", ""

    # --- Video targets ---
    if ext in ("mp4", "m4v", "mov"):
        return [
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        ], ext, ""
    if ext == "hevc":
        return [
            "-c:v", "libx265", "-preset", "medium", "-crf", "24", "-tag:v", "hvc1", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        ], "mp4", "_hevc"
    if ext == "av1":
        return [
            "-c:v", "libsvtav1", "-crf", "32", "-preset", "8", "-pix_fmt", "yuv420p",
            "-c:a", "libopus", "-b:a", "128k", "-movflags", "+faststart",
        ], "mp4", "_av1"
    if ext == "prores":
        return [
            "-c:v", "prores_ks", "-profile:v", "2", "-pix_fmt", "yuv422p10le",
            "-c:a", "pcm_s16le",
        ], "mov", "_prores"
    if ext == "mkv":
        return [
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
        ], "mkv", ""
    if ext == "webm":
        return [
            "-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-row-mt", "1",
            "-c:a", "libopus", "-b:a", "128k",
        ], "webm", ""
    if ext == "avi":
        return ["-c:v", "mpeg4", "-q:v", "3", "-c:a", "libmp3lame", "-q:a", "2"], "avi", ""
    if ext == "flv":
        return [
            "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
        ], "flv", ""
    if ext == "f4v":
        return [
            "-f", "mp4", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        ], "f4v", ""
    if ext == "wmv":
        return ["-c:v", "wmv2", "-b:v", "2500k", "-c:a", "wmav2", "-b:a", "192k"], "wmv", ""
    if ext == "asf":
        return ["-f", "asf", "-c:v", "wmv2", "-b:v", "2500k", "-c:a", "wmav2", "-b:a", "192k"], "asf", ""
    if ext in ("mpeg", "mpg"):
        return ["-c:v", "mpeg2video", "-q:v", "3", "-c:a", "mp2", "-b:a", "192k"], ext, ""
    if ext == "vob":
        return ["-f", "vob", "-c:v", "mpeg2video", "-q:v", "3", "-c:a", "mp2", "-b:a", "192k"], "vob", ""
    if ext in ("ts", "mts", "m2ts"):
        return [
            "-f", "mpegts", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
        ], ext, ""
    if ext in ("3gp", "3g2"):
        return [
            "-c:v", "libx264", "-vf", "scale='min(640,iw)':-2", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", "-ar", "44100",
        ], ext, ""
    if ext == "ogv":
        return ["-c:v", "libtheora", "-q:v", "6", "-c:a", "libvorbis", "-q:a", "4"], "ogv", ""
    if ext == "mxf":
        return ["-c:v", "mpeg2video", "-pix_fmt", "yuv422p", "-c:a", "pcm_s16le", "-ar", "48000"], "mxf", ""
    if ext == "nut":
        return [
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
        ], "nut", ""
    if ext == "dv":
        return [
            "-c:v", "dvvideo",
            "-vf", "scale=720:576:force_original_aspect_ratio=decrease,pad=720:576:(ow-iw)/2:(oh-ih)/2",
            "-r", "25", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        ], "dv", ""
    if ext == "ivf":
        return ["-an", "-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-row-mt", "1"], "ivf", ""
    if ext == "y4m":
        return ["-an", "-pix_fmt", "yuv420p"], "y4m", ""
    if ext == "swf":
        return ["-f", "swf", "-c:v", "flv1", "-q:v", "4", "-c:a", "libmp3lame", "-ar", "44100", "-b:a", "128k"], "swf", ""

    return [], ext, ""


def _run_ffmpeg_with_progress(
    cmd: List[str],
    duration: Optional[float],
    pct_start: int,
    pct_end: int,
    label_prefix: str,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
    cleanup_path: Optional[Path] = None,
) -> None:
    """Execute one FFmpeg command and map real progress into [pct_start, pct_end]."""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        startupinfo=get_subprocess_startupinfo(),
        creationflags=get_subprocess_creationflags(),
    )

    stderr_lines: List[str] = []

    def _drain_stderr():
        if proc.stderr:
            for line in proc.stderr:
                stderr_lines.append(line.strip())

    err_thread = threading.Thread(target=_drain_stderr, daemon=True)
    err_thread.start()

    last_pct = pct_start
    span = max(1, pct_end - pct_start)
    try:
        if proc.stdout:
            for raw_line in proc.stdout:
                if cancel_event.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    if cleanup_path and cleanup_path.exists():
                        try:
                            cleanup_path.unlink()
                        except OSError:
                            pass
                    raise ConversionCancelled("Конвертация отменена пользователем.")

                line = raw_line.strip()
                if "=" not in line:
                    continue
                key, val = line.split("=", 1)
                if key in ("out_time_us", "out_time_ms") and duration and duration > 0:
                    try:
                        secs = int(val) / 1_000_000.0
                        frac = max(0.0, min(1.0, secs / duration))
                        pct = int(min(pct_end, pct_start + frac * span))
                        if pct > last_pct:
                            last_pct = pct
                            progress_cb(pct, f"{label_prefix} {pct}%")
                    except ValueError:
                        pass
                elif key == "progress" and val == "end":
                    progress_cb(pct_end, f"{label_prefix} {pct_end}%")

        ret = proc.wait()
        err_thread.join(timeout=2)
        if cancel_event.is_set():
            if cleanup_path and cleanup_path.exists():
                try:
                    cleanup_path.unlink()
                except OSError:
                    pass
            raise ConversionCancelled("Конвертация отменена пользователем.")

        if ret != 0:
            if cleanup_path and cleanup_path.exists():
                try:
                    cleanup_path.unlink()
                except OSError:
                    pass
            err_msg = "\n".join(line for line in stderr_lines if line)[-400:]
            raise RuntimeError(f"Ошибка FFmpeg: {err_msg or f'код возврата {ret}'}")
    except ConversionCancelled:
        raise
    except Exception:
        if proc.poll() is None:
            proc.kill()
        raise


def _convert_audio_to_waveform_video(
    ffmpeg: str,
    src: Path,
    dst: Path,
    target_ext: str,
    duration: Optional[float],
    max_size_mb: Optional[float],
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
) -> Path:
    """Turn an audio file into a sleek dark 1280x720 HD video with live audio waveform."""
    ext = target_ext.lower().lstrip(".")
    fc = (
        "color=c=#0C0F16:s=1280x720:r=25[bg];"
        "[0:a]showwaves=s=1280x280:mode=cline:colors=#6366F1|#38BDF8:rate=25[wave];"
        "[bg][wave]overlay=0:(H-h)/2:shortest=1,format=yuv420p[v]"
    )

    v_kbps_args: List[str] = []
    if max_size_mb and max_size_mb > 0 and duration and duration > 0:
        target_bytes = max(80 * 1024, int(max_size_mb * 1024 * 1024))
        total_kbps = (target_bytes * 8.0 * 0.92) / duration / 1000.0
        a_kbps = 128 if total_kbps >= 450 else 96
        v_kbps = max(120, int(total_kbps - a_kbps))
        v_kbps_args = ["-b:v", f"{v_kbps}k", "-maxrate", f"{int(v_kbps * 1.4)}k", "-bufsize", f"{int(v_kbps * 2)}k"]
    else:
        a_kbps = 192

    if ext == "webm":
        v_args = ["-c:v", "libvpx-vp9", *(v_kbps_args or ["-crf", "30", "-b:v", "0"]), "-row-mt", "1"]
        a_args = ["-c:a", "libopus", "-b:a", f"{min(a_kbps, 160)}k"]
        extra: List[str] = []
    elif ext == "avi":
        v_args = ["-c:v", "mpeg4", *(v_kbps_args or ["-q:v", "3"])]
        a_args = ["-c:a", "libmp3lame", "-b:a", f"{a_kbps}k"]
        extra = []
    else:
        v_args = ["-c:v", "libx264", "-preset", "fast", *(v_kbps_args or ["-crf", "20"])]
        a_args = ["-c:a", "aac", "-b:a", f"{a_kbps}k"]
        extra = ["-movflags", "+faststart"] if ext in ("mp4", "mov") else []

    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-progress", "pipe:1", "-nostats",
        "-i", str(src),
        "-filter_complex", fc,
        "-map", "[v]", "-map", "0:a:0",
        *v_args, *a_args, *extra,
        "-shortest",
        str(dst),
    ]
    _run_ffmpeg_with_progress(
        cmd, duration, 5, 98, "Рендер аудио-видео…", progress_cb, cancel_event, cleanup_path=dst
    )
    return dst


def convert_image_to_video(
    src_png: Path,
    output_dir: Path,
    stem: str,
    target_ext: str,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
    duration_sec: float = 5.0,
) -> Path:
    """Convert a static image (pre-decoded to PNG) into a crisp 5-second video clip."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Для конвертации изображения в видео требуется FFmpeg.")

    ext = target_ext.lower().lstrip(".")
    dst = unique_output_path(output_dir, stem, ext)
    vf = "scale='trunc(iw/2)*2':'trunc(ih/2)*2',format=yuv420p"

    if ext == "webm":
        v_args = ["-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-row-mt", "1"]
        extra: List[str] = []
    else:
        v_args = ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-tune", "stillimage"]
        extra = ["-movflags", "+faststart"] if ext in ("mp4", "mov") else []

    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-progress", "pipe:1", "-nostats",
        "-loop", "1", "-i", str(src_png),
        "-t", f"{duration_sec:.1f}",
        "-vf", vf, "-r", "30",
        *v_args, *extra,
        str(dst),
    ]
    _run_ffmpeg_with_progress(
        cmd, duration_sec, 25, 98, f"Создание {ext.upper()}…", progress_cb, cancel_event, cleanup_path=dst
    )
    progress_cb(100, "Готово")
    return dst


def _convert_video_compressed(
    ffmpeg: str,
    src: Path,
    dst: Path,
    target_ext: str,
    max_size_mb: float,
    info: Dict[str, object],
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
) -> Path:
    """Two-pass perceptual video compression to fit cleanly within max_size_mb."""
    duration = float(info["duration"])
    has_audio = bool(info["has_audio"])
    height = int(info.get("height") or 0)

    target_bytes = max(50 * 1024, int(max_size_mb * 1024 * 1024))
    total_kbps = (target_bytes * 8.0 * 0.93) / duration / 1000.0

    if not has_audio:
        audio_kbps = 0
    elif total_kbps >= 650:
        audio_kbps = 128
    elif total_kbps >= 320:
        audio_kbps = 96
    elif total_kbps >= 160:
        audio_kbps = 64
    else:
        audio_kbps = 48

    video_kbps = max(80, int(total_kbps - audio_kbps))

    vf_args: List[str] = []
    if height > 1080 and video_kbps < 2500:
        vf_args = ["-vf", "scale=-2:1080:flags=lanczos"]
    elif height > 720 and video_kbps < 900:
        vf_args = ["-vf", "scale=-2:720:flags=lanczos"]
    elif height > 480 and video_kbps < 380:
        vf_args = ["-vf", "scale=-2:480:flags=lanczos"]

    ext = target_ext.lower().lstrip(".")
    null_sink = "NUL" if os.name == "nt" else "/dev/null"
    maxrate = int(video_kbps * 1.45)
    bufsize = int(video_kbps * 2.0)

    # 2-pass encoding for H.264 / H.265 / WebM
    if ext in ("mp4", "hevc", "mkv", "mov", "m4v", "flv", "f4v", "ts", "mts", "m2ts", "3gp", "3g2", "webm"):
        with tempfile.TemporaryDirectory(prefix="deconv_2pass_") as tmp:
            passlog = str(Path(tmp) / "ffmpeg2pass")
            if ext == "webm":
                v_common = [
                    "-c:v", "libvpx-vp9",
                    "-b:v", f"{video_kbps}k", "-maxrate", f"{maxrate}k", "-bufsize", f"{bufsize}k",
                    "-row-mt", "1", *vf_args,
                ]
                a_args = ["-c:a", "libopus", "-b:a", f"{audio_kbps}k"] if has_audio else ["-an"]
                extra_out: List[str] = []
                pass1_fmt = "webm"
            elif ext == "hevc":
                v_common = [
                    "-c:v", "libx265", "-preset", "medium", "-tag:v", "hvc1", "-pix_fmt", "yuv420p",
                    "-b:v", f"{video_kbps}k", "-maxrate", f"{maxrate}k", "-bufsize", f"{bufsize}k",
                    *vf_args,
                ]
                a_args = ["-c:a", "aac", "-b:a", f"{audio_kbps}k"] if has_audio else ["-an"]
                extra_out = ["-movflags", "+faststart"]
                pass1_fmt = "mp4"
            else:
                v_common = [
                    "-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p",
                    "-b:v", f"{video_kbps}k", "-maxrate", f"{maxrate}k", "-bufsize", f"{bufsize}k",
                    *vf_args,
                ]
                a_args = ["-c:a", "aac", "-b:a", f"{audio_kbps}k"] if has_audio else ["-an"]
                extra_out = []
                if ext in ("mp4", "mov", "m4v", "f4v"):
                    extra_out += ["-movflags", "+faststart"]
                if ext == "f4v":
                    extra_out += ["-f", "mp4"]
                elif ext in ("ts", "mts", "m2ts"):
                    extra_out += ["-f", "mpegts"]
                pass1_fmt = "mp4"

            cmd1 = [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-progress", "pipe:1", "-nostats",
                "-i", str(src), *v_common,
                "-pass", "1", "-passlogfile", passlog,
                "-an", "-f", pass1_fmt, null_sink,
            ]
            progress_cb(3, f"Сжатие до {max_size_mb:g} МБ (проход 1/2)…")
            _run_ffmpeg_with_progress(
                cmd1, duration, 3, 48, "Сжатие (проход 1/2)…", progress_cb, cancel_event
            )

            cmd2 = [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-progress", "pipe:1", "-nostats",
                "-i", str(src), *v_common,
                "-pass", "2", "-passlogfile", passlog,
                *a_args, *extra_out, str(dst),
            ]
            progress_cb(49, f"Сжатие до {max_size_mb:g} МБ (проход 2/2)…")
            _run_ffmpeg_with_progress(
                cmd2, duration, 49, 98, "Сжатие (проход 2/2)…", progress_cb, cancel_event, cleanup_path=dst
            )
        return dst

    # Single-pass targeted bitrate for AV1 and legacy containers
    codec_map = {
        "av1": (["-c:v", "libsvtav1", "-preset", "8", "-pix_fmt", "yuv420p"], ["-c:a", "libopus"]),
        "avi": (["-c:v", "mpeg4"], ["-c:a", "libmp3lame"]),
        "wmv": (["-c:v", "wmv2"], ["-c:a", "wmav2"]),
        "asf": (["-f", "asf", "-c:v", "wmv2"], ["-c:a", "wmav2"]),
        "mpeg": (["-c:v", "mpeg2video"], ["-c:a", "mp2"]),
        "mpg": (["-c:v", "mpeg2video"], ["-c:a", "mp2"]),
        "vob": (["-f", "vob", "-c:v", "mpeg2video"], ["-c:a", "mp2"]),
        "ogv": (["-c:v", "libtheora"], ["-c:a", "libvorbis"]),
    }
    vc, ac = codec_map.get(ext, (["-c:v", "libx264"], ["-c:a", "aac"]))
    a_args = [*ac, "-b:a", f"{audio_kbps}k"] if has_audio else ["-an"]
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-progress", "pipe:1", "-nostats",
        "-i", str(src),
        *vc, "-b:v", f"{video_kbps}k", "-maxrate", f"{maxrate}k", "-bufsize", f"{bufsize}k",
        *vf_args, *a_args, str(dst),
    ]
    _run_ffmpeg_with_progress(
        cmd, duration, 3, 98, f"Сжатие до {max_size_mb:g} МБ…", progress_cb, cancel_event, cleanup_path=dst
    )
    return dst


def convert_media(
    src: Path,
    output_dir: Path,
    stem: str,
    target_ext: str,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
    max_size_mb: Optional[float] = None,
) -> Path:
    """Convert video or audio using FFmpeg with real-time progress and optional target-MB compression."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(
            "FFmpeg не найден. Установите FFmpeg или положите ffmpeg.exe в папку bin рядом с программой."
        )

    progress_cb(2, "Анализ медиафайла…")
    info = probe_media_info(src)
    duration = info["duration"] if isinstance(info.get("duration"), (int, float)) else None
    has_video = bool(info.get("has_video"))
    ext = target_ext.lower().lstrip(".")

    # Video -> Single snapshot frame (PNG / JPG)
    if ext in ("png", "jpg", "jpeg"):
        dst = unique_output_path(output_dir, f"{stem}_frame", "jpg" if ext == "jpeg" else ext)
        seek_sec = min(1.0, (duration or 0.0) * 0.15)
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{seek_sec:.2f}", "-i", str(src),
            "-frames:v", "1", "-q:v", "2", str(dst),
        ]
        progress_cb(40, "Извлечение кадра…")
        _run_ffmpeg_with_progress(cmd, 1.0, 40, 98, "Извлечение кадра…", progress_cb, cancel_event, cleanup_path=dst)
        progress_cb(100, "Готово")
        return dst

    extra_args, out_ext, stem_suffix = _build_ffmpeg_args(ext)
    out_stem = f"{stem}{stem_suffix}"
    dst = unique_output_path(output_dir, out_stem, out_ext)

    # Audio -> Video (render sleek waveform visualizer video when source has no video track!)
    if not has_video and ext in VIDEO_OUTPUT_CONTAINERS:
        _convert_audio_to_waveform_video(
            ffmpeg, src, dst, ext, duration, max_size_mb, progress_cb, cancel_event
        )
        progress_cb(100, "Готово")
        return dst

    # Smart target-MB compression for video / audio
    if max_size_mb is not None and max_size_mb > 0 and duration and duration > 0:
        if ext in VIDEO_COMPRESS_EXTS:
            _convert_video_compressed(
                ffmpeg, src, dst, ext, max_size_mb, info, progress_cb, cancel_event
            )
            progress_cb(100, "Готово")
            return dst

        if ext in AUDIO_COMPRESS_EXTS:
            target_bytes = max(20 * 1024, int(max_size_mb * 1024 * 1024))
            audio_kbps = max(32, min(320, int((target_bytes * 8.0 * 0.96) / duration / 1000.0)))
            acodec_map = {
                "mp3": "libmp3lame",
                "aac": "aac",
                "m4a": "aac",
                "m4r": "aac",
                "m4b": "aac",
                "ogg": "libvorbis",
                "oga": "libvorbis",
                "opus": "libopus",
                "wma": "wmav2",
                "mp2": "mp2",
                "ac3": "ac3",
                "eac3": "eac3",
            }
            extra_args = ["-vn", "-c:a", acodec_map[ext], "-b:a", f"{audio_kbps}k"]
            if ext in ("m4r", "m4b"):
                extra_args = ["-vn", "-f", "ipod", "-c:a", "aac", "-b:a", f"{audio_kbps}k", "-movflags", "+faststart"]
            elif ext == "m4a":
                extra_args += ["-movflags", "+faststart"]
            elif ext == "oga":
                extra_args = ["-vn", "-f", "ogg", "-c:a", "libvorbis", "-b:a", f"{audio_kbps}k"]

    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-progress",
        "pipe:1",
        "-nostats",
        "-i",
        str(src),
        *extra_args,
        str(dst),
    ]
    _run_ffmpeg_with_progress(
        cmd, duration, 3, 98, "Кодирование…", progress_cb, cancel_event, cleanup_path=dst
    )
    progress_cb(100, "Готово")
    return dst
