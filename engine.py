# -*- coding: utf-8 -*-
"""Shared VoxCPM2 speech engine used by both server.py (web UI) and clone.py (CLI).

Everything that turns text + a reference voice into a finished WAV lives here:

- text chunking is done by the caller (``text_utils.chunk_text``)
- streaming chunk-by-chunk synthesis with a runaway guard and up to 3 attempts
- VoxCPM2 control instructions (emotion / style) -> reference-only mode
- chunks joined with configurable silence, optional ffmpeg speed adjustment
- final 48 kHz WAV written to the requested path
"""
from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Callable

CHUNK_SECONDS_PER_CHAR = 0.065  # rough VoxCPM2 speed, only used for the progress bar
MAX_ATTEMPTS = 3

ProgressFn = Callable[[dict], None]


def load_model(model_dir: str | Path, device: str = "cuda"):
    """Load VoxCPM2 with the denoiser off (the denoiser is 16 kHz and alters the voice)."""
    from voxcpm import VoxCPM

    return VoxCPM.from_pretrained(str(model_dir), load_denoiser=False, device=device, optimize=False)


def synthesis_mode(transcript: str, control: str) -> str:
    """Return ``hifi`` (transcript), ``control`` (emotion/style hint) or ``reference``."""
    if (control or "").strip():
        return "control"
    return "hifi" if (transcript or "").strip() else "reference"


def synthesize(
    model,
    chunks: list[str],
    *,
    voice_wav: str | Path,
    out_path: str | Path,
    transcript: str = "",
    control: str = "",
    cfg_value: float = 2.0,
    inference_timesteps: int = 10,
    seed: int | None = None,
    pause: float = 0.2,
    speed: float = 1.0,
    progress: ProgressFn | None = None,
) -> dict:
    """Synthesize ``chunks`` and write the finished WAV to ``out_path``.

    ``progress`` (optional) is called with dicts describing the job state, e.g.
    ``{"phase": "generating", "chunk": 1, "chunks_done": 0, "percent": 12.3, ...}``.

    Returns ``{duration, elapsed, chunks, mode, sample_rate}``. On failure the
    partially written file is removed and the exception is re-raised.
    """
    from audio_utils import audio_duration, change_speed
    from text_utils import build_control_text
    import numpy as np
    import soundfile as sf
    import torch

    def emit(fields: dict) -> None:
        if progress is not None:
            progress(fields)

    t0 = time.time()
    out = Path(out_path)
    n = len(chunks)
    if n == 0:
        raise ValueError("No text chunks to synthesize.")

    voice_wav = str(voice_wav)
    transcript = (transcript or "").strip()
    control = (control or "").strip()
    # VoxCPM2 control instructions (emotion / style) only work in reference-only
    # cloning, not together with prompt_text (hi-fi continuation).
    use_prompt = bool(transcript) and not control
    mode = synthesis_mode(transcript, control)
    out.parent.mkdir(parents=True, exist_ok=True)

    try:
        sr = int(model.tts_model.sample_rate)
        wavs: list[np.ndarray] = []
        with torch.inference_mode():
            if seed is not None:
                torch.manual_seed(int(seed))
            for i, chunk in enumerate(chunks):
                est = max(0.8, len(chunk) * CHUNK_SECONDS_PER_CHAR)
                limit = max(8.0, len(chunk) * 0.35)  # runaway guard (~6x typical duration)
                kwargs = dict(
                    text=build_control_text(control, chunk),
                    cfg_value=cfg_value,
                    inference_timesteps=inference_timesteps,
                    retry_badcase=False,  # not supported while streaming; we retry below
                )
                if use_prompt:
                    kwargs.update(
                        prompt_wav_path=voice_wav,
                        prompt_text=transcript,
                        reference_wav_path=voice_wav,
                    )
                else:
                    kwargs.update(reference_wav_path=voice_wav)

                parts: list[np.ndarray] = []
                got = 0.0
                for attempt in range(MAX_ATTEMPTS):
                    parts = []
                    got = 0.0
                    aborted = False
                    emit(
                        {
                            "state": "running",
                            "phase": "generating",
                            "chunk": i + 1,
                            "chunk_audio": 0.0,
                            "percent": round(97.0 * i / n, 1),
                            "message": (
                                f"Generating chunk {i + 1} of {n}…"
                                if attempt == 0
                                else f"Retrying chunk {i + 1} of {n}…"
                            ),
                        }
                    )
                    stream = model.generate_streaming(**kwargs)
                    try:
                        for piece in stream:
                            arr = np.asarray(piece, dtype=np.float32).reshape(-1)
                            if arr.size == 0:
                                continue
                            parts.append(arr)
                            got += arr.size / sr
                            if got > limit:
                                aborted = True
                                break
                            emit(
                                {
                                    "phase": "generating",
                                    "chunks_done": i,
                                    "chunk": i + 1,
                                    "chunk_audio": round(got, 2),
                                    "percent": round(97.0 * (i + min(0.96, got / est)) / n, 1),
                                }
                            )
                    finally:
                        stream.close()
                    if not aborted:
                        break
                wav = np.concatenate(parts) if parts else np.zeros(int(sr * 0.2), dtype=np.float32)
                wavs.append(wav.astype(np.float32))
                emit(
                    {
                        "chunks_done": i + 1,
                        "chunk": i + 1,
                        "chunk_audio": round(got, 2),
                        "percent": round(97.0 * (i + 1) / n, 1),
                    }
                )

        emit({"phase": "post", "message": "Assembling audio…", "percent": 98.0})
        pause_buf = np.zeros(int(sr * pause), dtype=np.float32) if pause > 0 else None
        pieces: list[np.ndarray] = []
        for i, w in enumerate(wavs):
            if i and pause_buf is not None:
                pieces.append(pause_buf)
            pieces.append(w)
        audio = np.concatenate(pieces)
        sf.write(str(out), audio, sr, subtype="PCM_16")

        if abs(speed - 1.0) > 1e-6:
            emit({"phase": "post", "message": "Adjusting speed…", "percent": 98.8})
            tmp = change_speed(out, speed=speed, dest=out.parent / f".speed-{uuid.uuid4().hex}.wav")
            try:
                tmp.replace(out)
            finally:
                tmp.unlink(missing_ok=True)

        return {
            "duration": round(audio_duration(out), 2),
            "elapsed": round(time.time() - t0, 1),
            "chunks": n,
            "mode": mode,
            "sample_rate": sr,
        }
    except BaseException:
        out.unlink(missing_ok=True)
        raise
