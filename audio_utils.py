# -*- coding: utf-8 -*-
"""Audio helpers for Howard voice cloning.

Browsers record the microphone as m4a/webm/ogg, which libsndfile cannot read.
Everything is converted to 24 kHz mono 16-bit WAV with the bundled ffmpeg
(imageio-ffmpeg), so the model only ever sees clean WAV files.
"""
from __future__ import annotations

import subprocess
import tempfile
import uuid
from pathlib import Path

TARGET_SR = 24000


def ffmpeg_exe() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def convert_to_wav(src: str | Path, dest: str | Path | None = None, sample_rate: int = TARGET_SR) -> Path:
    """Decode any audio file to mono WAV at 24 kHz using ffmpeg.

    If ``dest`` is None a temporary file is created.
    """
    src = Path(src)
    if not src.exists():
        raise FileNotFoundError(f"Audio file not found: {src}")
    if dest is None:
        dest = Path(tempfile.gettempdir()) / f"howard-ref-{uuid.uuid4().hex}.wav"
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        ffmpeg_exe(), "-y", "-loglevel", "error",
        "-i", str(src),
        "-ac", "1", "-ar", str(sample_rate), "-c:a", "pcm_s16le",
        str(dest),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not dest.exists() or dest.stat().st_size < 1024:
        raise RuntimeError(
            f"Could not decode audio '{src.name}': {res.stderr.strip() or 'ffmpeg produced no output'}"
        )
    return dest


def change_speed(src: str | Path, speed: float = 1.0, dest: str | Path | None = None) -> Path:
    """Change playback speed without changing pitch (ffmpeg ``atempo``).

    Returns ``src`` unchanged when ``speed`` is 1.0, otherwise the path of the
    new WAV file (``dest`` if given, else a temp file next to ``src``).
    """
    src = Path(src)
    speed = float(speed)
    if speed <= 0:
        raise ValueError("Speed must be positive.")
    if abs(speed - 1.0) < 1e-6:
        return src
    if dest is None:
        dest = src.with_name(f".speed-{uuid.uuid4().hex}.wav")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)

    # atempo accepts 0.5–2.0 per instance, so chain filters for extremes.
    filters: list[str] = []
    s = speed
    while s > 2.0:
        filters.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        filters.append("atempo=0.5")
        s /= 0.5
    filters.append(f"atempo={s:.6f}")

    cmd = [
        ffmpeg_exe(), "-y", "-loglevel", "error",
        "-i", str(src),
        "-filter:a", ",".join(filters),
        "-c:a", "pcm_s16le",
        str(dest),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not dest.exists() or dest.stat().st_size < 1024:
        dest.unlink(missing_ok=True)
        raise RuntimeError(
            f"Could not adjust speed: {res.stderr.strip() or 'ffmpeg produced no output'}"
        )
    return dest


def audio_duration(path: str | Path) -> float:
    import soundfile as sf

    return float(sf.info(str(path)).duration)
