#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VoxCPM2 Burmese voice-cloning CLI.

Reuses the voices saved from the web UI (voices\\<name>.wav + <name>.txt).
If a transcript exists it uses Hi-Fi cloning (prompt audio + transcript + reference).

Examples:
    python clone.py "မင်္ဂလာပါ ခင်ဗျာ" --voice my-voice
    python clone.py --text-file script.txt --voice my-voice --out output\\take1.wav
    python clone.py --list-voices
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT / "models" / "VoxCPM2"
VOICES_DIR = ROOT / "voices"
OUT_DIR = ROOT / "output"


def list_voices() -> list[str]:
    return sorted(p.stem for p in VOICES_DIR.glob("*.wav"))


def voice_paths(name: str) -> tuple[Path, Path]:
    return VOICES_DIR / f"{name}.wav", VOICES_DIR / f"{name}.txt"


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="VoxCPM2 Burmese voice-cloning CLI.")
    ap.add_argument("text", nargs="?", help="Text to speak (or use --text-file / stdin).")
    ap.add_argument("--text-file", help="UTF-8 text file with the text to speak.")
    ap.add_argument("--voice", help="Saved voice name in voices\\<name>.wav (see --list-voices).")
    ap.add_argument("--ref-audio", help="Reference voice file (any audio format, converted automatically).")
    ap.add_argument("--ref-text", help="Transcript of the reference audio (overrides voices\\<name>.txt).")
    ap.add_argument("--reference-only", action="store_true", help="Ignore the transcript (reference-only cloning).")
    ap.add_argument("--list-voices", action="store_true", help="List saved voices and exit.")
    ap.add_argument("--out", help="Output wav path (default: output\\clone-<timestamp>.wav).")
    ap.add_argument("--max-chars", type=int, default=90, help="Characters per synthesis chunk (default 90).")
    ap.add_argument("--cfg", type=float, default=2.0, help="CFG guidance (1.0-3.0, default 2.0).")
    ap.add_argument("--steps", type=int, default=10, help="Diffusion steps (default 10).")
    ap.add_argument("--seed", type=int, default=42)
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)

    if args.list_voices:
        names = list_voices()
        print("Saved voices: " + (", ".join(names) if names else "(none yet)"))
        return 0

    if args.text_file:
        text = Path(args.text_file).read_text(encoding="utf-8")
    elif args.text:
        text = args.text
    elif not sys.stdin.isatty():
        text = sys.stdin.read()
    else:
        raise SystemExit("No text given. Pass text as an argument or use --text-file.")

    from text_utils import chunk_text

    chunks = chunk_text(text, args.max_chars)
    if not chunks:
        raise SystemExit("Text is empty.")

    if args.voice:
        ref_audio, txt_path = voice_paths(args.voice)
    elif args.ref_audio:
        ref_audio = Path(args.ref_audio).expanduser().resolve()
        txt_path = ref_audio.with_suffix(".txt")
    else:
        ref_audio, txt_path = voice_paths("my-voice")
    if not ref_audio.exists():
        raise SystemExit(
            f"Reference audio not found: {ref_audio}\n"
            f"Available voices: {', '.join(list_voices()) or '(none)'}"
        )

    from audio_utils import audio_duration, convert_to_wav

    ref_wav = convert_to_wav(ref_audio)
    dur = audio_duration(ref_wav)

    transcript = None
    if not args.reference_only:
        if args.ref_text:
            transcript = args.ref_text.strip()
        elif txt_path.exists():
            transcript = txt_path.read_text(encoding="utf-8").strip()
    mode = "hi-fi (audio+transcript)" if transcript else "reference-only"
    print(f"Reference: {ref_audio} ({dur:.1f}s) | mode: {mode} | chunks: {len(chunks)}", flush=True)

    import numpy as np
    import soundfile as sf
    import torch
    from voxcpm import VoxCPM

    t0 = time.time()
    print("Loading VoxCPM2 ...", flush=True)
    model = VoxCPM.from_pretrained(str(MODEL_DIR), load_denoiser=False, device="cuda", optimize=False)
    print(f"Model loaded in {time.time() - t0:.1f}s", flush=True)

    sr = int(model.tts_model.sample_rate)
    wavs: list[np.ndarray] = []
    t_gen = time.time()
    with torch.inference_mode():
        torch.manual_seed(args.seed)
        for chunk in chunks:
            kwargs = dict(
                text=chunk,
                cfg_value=args.cfg,
                inference_timesteps=args.steps,
                retry_badcase=True,
            )
            if transcript:
                kwargs.update(
                    prompt_wav_path=str(ref_wav),
                    prompt_text=transcript,
                    reference_wav_path=str(ref_wav),
                )
            else:
                kwargs.update(reference_wav_path=str(ref_wav))
            wavs.append(np.asarray(model.generate(**kwargs), dtype=np.float32).reshape(-1))

    pause = np.zeros(int(sr * 0.2), dtype=np.float32)
    pieces: list[np.ndarray] = []
    for i, w in enumerate(wavs):
        if i:
            pieces.append(pause)
        pieces.append(w)
    audio = np.concatenate(pieces)

    out = Path(args.out) if args.out else OUT_DIR / f"clone-{datetime.now():%Y%m%d-%H%M%S}.wav"
    out = out.expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out), audio, sr, subtype="PCM_16")
    print(f"Done in {time.time() - t_gen:.1f}s -> {out} ({len(audio) / sr:.1f}s, {sr} Hz)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
