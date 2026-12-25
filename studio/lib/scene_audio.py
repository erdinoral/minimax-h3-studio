"""Explicit audio routing for a single Scene clip."""
from pathlib import Path
import re


def validate_source(name, mode, root):
    if mode not in ("reference", "original", "performance"):
        raise ValueError("Choose an audio mode: reference, original or performance")
    if not re.fullmatch(r"h3_voice_[A-Za-z0-9_-]+\.(wav|mp3|flac|ogg|m4a|aac)", name or ""):
        raise ValueError("Invalid uploaded audio file")
    path = Path(root) / name
    if not path.is_file():
        raise ValueError("Uploaded audio is missing; select it again")
    return path


def atempo_chain(ratio):
    """ffmpeg atempo filters that turn `ratio` (source length / video length) into one chain."""
    filters = []
    value = float(ratio)
    if value <= 0:
        raise ValueError("Audio stretch ratio must be positive")
    while value < 0.5:
        filters.append("atempo=0.5")
        value /= 0.5
    while value > 2.0:
        filters.append("atempo=2.0")
        value /= 2.0
    filters.append(f"atempo={value:.6f}")
    return ",".join(filters)


def _stream_duration(path, selector):
    import subprocess
    from .music import _ffprobe
    result = subprocess.run([
        _ffprobe(), "-v", "error", "-select_streams", selector,
        "-show_entries", "stream=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    ], capture_output=True, text=True)
    try:
        return float((result.stdout or "").strip())
    except ValueError:
        return 0.0


def attach_audio_fitted(video, source):
    """Put `source` audio on `video`, stretching it so the soundtrack ends with the pictures."""
    import subprocess
    from .music import _ffmpeg
    video, source = Path(video), Path(source)
    output = video.with_name(video.stem + "_audio.mp4")
    video_seconds = _stream_duration(video, "v:0")
    audio_seconds = _stream_duration(source, "a:0")
    stretch = video_seconds > 0.05 and audio_seconds > 0.05 and abs(video_seconds - audio_seconds) > 1 / 24
    try:
        command = [_ffmpeg(), "-y", "-i", str(video), "-i", str(source), "-map", "0:v:0"]
        if stretch:
            command += ["-filter_complex", f"[1:a]{atempo_chain(audio_seconds / video_seconds)}[a]", "-map", "[a]"]
        else:
            command += ["-map", "1:a:0"]
        command += ["-c:v", "copy", "-c:a", "aac", "-shortest", str(output)]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode or not output.is_file():
            raise RuntimeError("Audio attachment failed: " + result.stderr[-400:])
        output.replace(video)
    finally:
        output.unlink(missing_ok=True)


def refit_embedded_audio(video):
    """Stretch a clip's own audio to its picture length. Matching clocks are left alone."""
    import subprocess
    from .music import _ffmpeg
    video = Path(video)
    video_seconds = _stream_duration(video, "v:0")
    audio_seconds = _stream_duration(video, "a:0")
    if video_seconds <= 0.05 or audio_seconds <= 0.05 or abs(video_seconds - audio_seconds) <= 1 / 24:
        return False
    output = video.with_name(video.stem + "_refit.mp4")
    try:
        command = [_ffmpeg(), "-y", "-i", str(video), "-filter_complex",
                   f"[0:a]{atempo_chain(audio_seconds / video_seconds)}[a]",
                   "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", str(output)]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode or not output.is_file():
            raise RuntimeError("Audio refit failed: " + result.stderr[-400:])
        output.replace(video)
    finally:
        output.unlink(missing_ok=True)
    return True


def replace_audio(video, source):
    import subprocess
    from .music import _ffmpeg
    video = Path(video)
    output = video.with_name(video.stem + "_audio.mp4")
    try:
        result = subprocess.run([_ffmpeg(), "-y", "-i", str(video), "-i", str(source),
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
            "-af", "apad", "-shortest", str(output)], capture_output=True, text=True)
        if result.returncode or not output.is_file():
            raise RuntimeError("Audio attachment failed: " + result.stderr[-400:])
        output.replace(video)
    finally:
        output.unlink(missing_ok=True)
