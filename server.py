#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VoxCPM2 voice clone — minimal local web server (no Gradio).

Run:  python server.py
Then open http://127.0.0.1:7860

Endpoints:
  GET    /api/status
  GET    /api/voices
  POST   /api/voices            {name, transcript, audio: dataURL}
  DELETE /api/voices/<name>
  GET    /api/voices/<name>/audio
  POST   /api/generate          {text, voice, speed?, pause?, control?, cfg_value?,
                                 inference_timesteps?, seed?, max_chars?} -> {job_id}
  GET    /api/jobs/<job_id>     progress / result of a generation job
  GET    /api/audio/<file>
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import traceback
import uuid
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
VOICES = ROOT / "voices"
OUTPUT = ROOT / "output"
MODEL_DIR = ROOT / "models" / "VoxCPM2"
HOST = "127.0.0.1"
PORT = int(os.environ.get("VOICE_CLONE_PORT", "7860"))
MAX_BODY = 200 * 1024 * 1024  # 200 MB upload cap

_state: dict = {"ready": False, "loading": True, "error": None, "model": None, "load_seconds": None}
_state_lock = threading.Lock()
_gpu_lock = threading.Lock()

TEXT_MAX = 10000
CONTROL_MAX = 200
CHUNK_SECONDS_PER_CHAR = 0.065  # rough VoxCPM2 speed, only used for the progress bar
JOB_KEEP_SECONDS = 3600
JOB_MAX = 200

_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".json": "application/json",
}


# --------------------------------------------------------------------------- model
def load_model() -> None:
    try:
        import torch  # noqa: F401
        from voxcpm import VoxCPM

        t0 = time.time()
        print("[model] loading VoxCPM2 ...", flush=True)
        model = VoxCPM.from_pretrained(
            str(MODEL_DIR),
            load_denoiser=False,
            device="cuda",
            optimize=False,
        )
        with _state_lock:
            _state.update(model=model, ready=True, loading=False, error=None, load_seconds=time.time() - t0)
        print(f"[model] ready in {time.time() - t0:.1f}s", flush=True)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        with _state_lock:
            _state.update(loading=False, error=f"{type(e).__name__}: {e}")


# --------------------------------------------------------------------------- voices
def clean_name(name: str) -> str:
    name = (name or "").strip()
    name = re.sub(r'[\\/:*?"<>|]+', "", name)
    name = re.sub(r"\s+", "-", name)
    return name[:60]


def voice_paths(name: str) -> tuple[Path, Path]:
    return VOICES / f"{name}.wav", VOICES / f"{name}.txt"


def list_voices_info() -> list[dict]:
    import soundfile as sf

    out: list[dict] = []
    for wav in sorted(VOICES.glob("*.wav")):
        txt = wav.with_suffix(".txt")
        try:
            duration = round(float(sf.info(str(wav)).duration), 2)
        except Exception:
            duration = None
        out.append(
            {
                "name": wav.stem,
                "duration": duration,
                "has_transcript": txt.exists() and bool(txt.read_text(encoding="utf-8").strip()),
            }
        )
    return out


def save_voice(payload: dict) -> dict:
    from audio_utils import audio_duration, convert_to_wav

    name = clean_name(payload.get("name", ""))
    if not name:
        raise ValueError("Enter a voice name.")
    data = payload.get("audio") or ""
    if not isinstance(data, str) or not data:
        raise ValueError("Record or upload a voice recording first.")
    if "," in data and data.startswith("data:"):
        _, b64 = data.split(",", 1)
    else:
        b64 = data
    try:
        raw = base64.b64decode(b64)
    except Exception as e:
        raise ValueError(f"Could not read the recording: {e}")
    if not raw:
        raise ValueError("The recording is empty.")

    VOICES.mkdir(parents=True, exist_ok=True)
    tmp = OUTPUT / f".upload-{uuid.uuid4().hex}.bin"
    try:
        tmp.write_bytes(raw)
        wav_path, txt_path = voice_paths(name)
        convert_to_wav(tmp, wav_path)
    finally:
        tmp.unlink(missing_ok=True)

    duration = audio_duration(wav_path)
    if duration < 2.0:
        wav_path.unlink(missing_ok=True)
        raise ValueError("The recording is too short — please record 10–30 seconds.")
    transcript = (payload.get("transcript") or "").strip()
    if transcript:
        txt_path.write_text(transcript, encoding="utf-8")
    else:
        txt_path.unlink(missing_ok=True)
    return {"name": name, "duration": round(duration, 2), "has_transcript": bool(transcript)}


def delete_voice(name: str) -> dict:
    name = clean_name(unquote(name))
    if not name:
        raise ValueError("Voice name is required.")
    wav_path, txt_path = voice_paths(name)
    if not wav_path.exists():
        raise ValueError(f"Voice '{name}' not found.")
    wav_path.unlink(missing_ok=True)
    txt_path.unlink(missing_ok=True)
    return {"deleted": name}


# --------------------------------------------------------------------------- generate
def _opt_float(payload: dict, key: str, default: float, lo: float, hi: float, label: str) -> float:
    raw = payload.get(key)
    if raw is None or raw == "":
        return default
    try:
        val = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number.")
    if not (lo <= val <= hi):
        raise ValueError(f"{label} must be between {lo:g} and {hi:g}.")
    return val


def _opt_int(payload: dict, key: str, default: int, lo: int, hi: int, label: str) -> int:
    raw = payload.get(key)
    if raw is None or raw == "":
        return default
    try:
        f = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a whole number.")
    if not f.is_integer():
        raise ValueError(f"{label} must be a whole number.")
    val = int(f)
    if not (lo <= val <= hi):
        raise ValueError(f"{label} must be between {lo} and {hi}.")
    return val


def parse_generation_options(payload: dict) -> dict:
    control = str(payload.get("control") or payload.get("emotion") or "")
    control = re.sub(r"[()\r\n]+", " ", control)
    control = re.sub(r"\s+", " ", control).strip()
    if len(control) > CONTROL_MAX:
        raise ValueError(f"Emotion / style hint is too long (max {CONTROL_MAX} characters).")

    seed = None
    raw_seed = payload.get("seed")
    if raw_seed is not None and raw_seed != "":
        try:
            f = float(raw_seed)
        except (TypeError, ValueError):
            raise ValueError("Seed must be a whole number.")
        if not f.is_integer():
            raise ValueError("Seed must be a whole number.")
        seed = int(f)

    return {
        "speed": _opt_float(payload, "speed", 1.0, 0.5, 2.0, "Speed"),
        "pause": _opt_float(payload, "pause", 0.2, 0.0, 2.0, "Pause between sentences"),
        "control": control,
        "cfg_value": _opt_float(payload, "cfg_value", 2.0, 0.1, 10.0, "CFG guidance"),
        "inference_timesteps": _opt_int(payload, "inference_timesteps", 10, 1, 100, "Diffusion steps"),
        "max_chars": _opt_int(payload, "max_chars", 90, 20, 200, "Max characters per chunk"),
        "seed": seed,
    }


def _prepare_generation(payload: dict) -> dict:
    from text_utils import chunk_text

    with _state_lock:
        ready, model, error = _state["ready"], _state["model"], _state["error"]
    if not ready or model is None:
        if error:
            raise ValueError(f"The model failed to load: {error}")
        raise ValueError("The model is still loading — wait a few seconds and try again.")

    text = (payload.get("text") or "").strip()
    if not text:
        raise ValueError("Enter the Burmese text to speak.")
    if len(text) > TEXT_MAX:
        raise ValueError(f"Text is too long (max {TEXT_MAX:,} characters).")

    voice = clean_name(payload.get("voice", ""))
    wav_path, txt_path = voice_paths(voice)
    if not voice or not wav_path.exists():
        raise ValueError("Choose a saved voice first.")
    transcript = txt_path.read_text(encoding="utf-8").strip() if txt_path.exists() else ""

    opts = parse_generation_options(payload)
    chunks = chunk_text(text, opts["max_chars"])
    if not chunks:
        raise ValueError("Text is empty.")
    return {"text": text, "voice": voice, "wav_path": str(wav_path), "transcript": transcript, "chunks": chunks, "opts": opts}


def _prune_jobs(now: float) -> None:
    # caller must hold _jobs_lock
    for jid in [j for j, job in _jobs.items() if now - job["updated"] > JOB_KEEP_SECONDS]:
        _jobs.pop(jid, None)
    if len(_jobs) > JOB_MAX:
        for jid in sorted(_jobs, key=lambda k: _jobs[k]["created"])[: len(_jobs) - JOB_MAX]:
            _jobs.pop(jid, None)


def _update_job(job_id: str, **fields) -> None:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            return
        job.update(fields)
        job["updated"] = time.time()


def _job_snapshot(job_id: str) -> dict | None:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            return None
        snap = {k: v for k, v in job.items() if k not in ("created", "updated")}
    if snap["state"] in ("done", "error"):
        snap["elapsed"] = job["elapsed"]
    else:
        snap["elapsed"] = round(time.time() - job["created"], 1)
    return snap


def start_generation(payload: dict) -> dict:
    spec = _prepare_generation(payload)
    job_id = uuid.uuid4().hex[:16]
    now = time.time()
    with _jobs_lock:
        _prune_jobs(now)
        _jobs[job_id] = {
            "id": job_id,
            "state": "queued",
            "phase": "queued",
            "message": "Starting…",
            "percent": 0.0,
            "chunks": len(spec["chunks"]),
            "chunks_done": 0,
            "chunk": 0,
            "chunk_audio": 0.0,
            "error": None,
            "result": None,
            "elapsed": 0.0,
            "created": now,
            "updated": now,
        }
    threading.Thread(target=_run_generate_job, args=(job_id, spec), name=f"generate-{job_id[:6]}", daemon=True).start()
    return {"job_id": job_id, "state": "queued", "chunks": len(spec["chunks"])}


def _run_generate_job(job_id: str, spec: dict) -> None:
    from audio_utils import audio_duration, change_speed
    from text_utils import build_control_text
    import numpy as np
    import soundfile as sf
    import torch

    t0 = time.time()
    opts = spec["opts"]
    chunks = spec["chunks"]
    n = len(chunks)
    voice = spec["voice"]
    wav_path = spec["wav_path"]
    transcript = spec["transcript"]
    control = opts["control"]
    # VoxCPM2 control instructions (emotion / style) only work in reference-only
    # cloning, not together with prompt_text (hi-fi continuation).
    use_prompt = bool(transcript) and not control
    mode = "control" if control else ("hifi" if use_prompt else "reference")
    out: Path | None = None

    try:
        with _state_lock:
            model, ready = _state["model"], _state["ready"]
        if not ready or model is None:
            raise RuntimeError("The model is not ready.")

        if not _gpu_lock.acquire(blocking=False):
            _update_job(job_id, state="running", phase="waiting", message="Waiting for the previous generation to finish…")
            _gpu_lock.acquire()
        try:
            sr = int(model.tts_model.sample_rate)
            wavs: list[np.ndarray] = []
            with torch.inference_mode():
                if opts["seed"] is not None:
                    torch.manual_seed(opts["seed"])
                for i, chunk in enumerate(chunks):
                    est = max(0.8, len(chunk) * CHUNK_SECONDS_PER_CHAR)
                    limit = max(8.0, len(chunk) * 0.35)  # runaway guard (~6x typical duration)
                    kwargs = dict(
                        text=build_control_text(control, chunk),
                        cfg_value=opts["cfg_value"],
                        inference_timesteps=opts["inference_timesteps"],
                        retry_badcase=False,  # not supported while streaming; we retry below
                    )
                    if use_prompt:
                        kwargs.update(
                            prompt_wav_path=wav_path,
                            prompt_text=transcript,
                            reference_wav_path=wav_path,
                        )
                    else:
                        kwargs.update(reference_wav_path=wav_path)

                    parts: list[np.ndarray] = []
                    got = 0.0
                    for attempt in range(3):
                        parts = []
                        got = 0.0
                        aborted = False
                        _update_job(
                            job_id,
                            state="running",
                            phase="generating",
                            chunk=i + 1,
                            chunk_audio=0.0,
                            percent=round(97.0 * i / n, 1),
                            message=(f"Generating chunk {i + 1} of {n}…" if attempt == 0 else f"Retrying chunk {i + 1} of {n}…"),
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
                                _update_job(
                                    job_id,
                                    chunks_done=i,
                                    chunk=i + 1,
                                    chunk_audio=round(got, 2),
                                    percent=round(97.0 * (i + min(0.96, got / est)) / n, 1),
                                )
                        finally:
                            stream.close()
                        if not aborted:
                            break
                    wav = np.concatenate(parts) if parts else np.zeros(int(sr * 0.2), dtype=np.float32)
                    wavs.append(wav.astype(np.float32))
                    _update_job(job_id, chunks_done=i + 1, chunk=i + 1, chunk_audio=round(got, 2), percent=round(97.0 * (i + 1) / n, 1))
        finally:
            _gpu_lock.release()

        _update_job(job_id, phase="post", message="Assembling audio…", percent=98.0)
        pause = np.zeros(int(sr * opts["pause"]), dtype=np.float32) if opts["pause"] > 0 else None
        pieces: list[np.ndarray] = []
        for i, w in enumerate(wavs):
            if i and pause is not None:
                pieces.append(pause)
            pieces.append(w)
        audio = np.concatenate(pieces)

        OUTPUT.mkdir(parents=True, exist_ok=True)
        filename = f"clone-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}.wav"
        out = OUTPUT / filename
        sf.write(str(out), audio, sr, subtype="PCM_16")

        if abs(opts["speed"] - 1.0) > 1e-6:
            _update_job(job_id, phase="post", message="Adjusting speed…", percent=98.8)
            tmp = change_speed(out, speed=opts["speed"], dest=OUTPUT / f".speed-{uuid.uuid4().hex}.wav")
            try:
                tmp.replace(out)
            finally:
                tmp.unlink(missing_ok=True)

        result = {
            "url": f"/api/audio/{filename}",
            "filename": filename,
            "duration": round(audio_duration(out), 2),
            "elapsed": round(time.time() - t0, 1),
            "chunks": n,
            "mode": mode,
            "voice": voice,
            "sample_rate": sr,
            "options": {
                "speed": opts["speed"],
                "pause": opts["pause"],
                "control": control,
                "cfg_value": opts["cfg_value"],
                "inference_timesteps": opts["inference_timesteps"],
                "seed": opts["seed"],
            },
        }
        _update_job(
            job_id,
            state="done",
            phase="done",
            percent=100.0,
            message="Done",
            chunk_audio=0.0,
            result=result,
            elapsed=result["elapsed"],
        )
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        if out is not None:
            out.unlink(missing_ok=True)
        _update_job(
            job_id,
            state="error",
            phase="error",
            message="Generation failed",
            error=str(e) or type(e).__name__,
            elapsed=round(time.time() - t0, 1),
        )


# --------------------------------------------------------------------------- http
class Handler(BaseHTTPRequestHandler):
    server_version = "VoiceClone/2.0"

    def log_message(self, fmt, *args):  # quiet
        pass

    # -- helpers
    def _json(self, obj: dict, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _file(self, path: Path, ctype: str | None = None, cache: bool = True) -> None:
        if not path.exists() or not path.is_file():
            self._json({"error": "Not found"}, 404)
            return
        size = path.stat().st_size
        ctype = ctype or MIME.get(path.suffix.lower(), "application/octet-stream")

        # Byte-range support (needed by browsers to seek/scrub <audio>).
        start, end, partial = 0, size - 1, False
        range_header = self.headers.get("Range")
        if range_header and size > 0:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if m and (m.group(1) or m.group(2)):
                if m.group(1) == "":
                    start = max(0, size - int(m.group(2)))
                else:
                    start = int(m.group(1))
                    if m.group(2) != "":
                        end = int(m.group(2))
                end = min(end, size - 1)
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                partial = True
        length = end - start + 1 if size > 0 else 0

        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "public, max-age=3600" if cache else "no-store")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with path.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise ValueError("Upload is too large (max 200 MB).")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _safe_static(self, rel: str) -> Path | None:
        target = (STATIC / rel).resolve()
        if STATIC.resolve() in target.parents and target.is_file():
            return target
        return None

    # -- routes
    def do_GET(self):  # noqa: N802
        try:
            path = unquote(urlparse(self.path).path)
            if path in ("/", "/index.html"):
                self._file(STATIC / "index.html", "text/html; charset=utf-8", cache=False)
                return
            if path.startswith("/static/"):
                f = self._safe_static(path[len("/static/"):])
                self._file(f, cache=False) if f else self._json({"error": "Not found"}, 404)
                return
            if path == "/api/status":
                with _state_lock:
                    payload = {
                        "ready": _state["ready"],
                        "loading": _state["loading"],
                        "error": _state["error"],
                        "load_seconds": _state["load_seconds"],
                        "model": "VoxCPM2",
                        "device": "cuda",
                    }
                self._json(payload)
                return
            if path == "/api/voices":
                self._json({"voices": list_voices_info()})
                return
            m = re.fullmatch(r"/api/voices/([^/]+)/audio", path)
            if m:
                name = clean_name(unquote(m.group(1)))
                self._file(VOICES / f"{name}.wav", "audio/wav")
                return
            m = re.fullmatch(r"/api/jobs/([A-Za-z0-9_-]+)", path)
            if m:
                snap = _job_snapshot(m.group(1))
                if snap is None:
                    self._json({"error": "Generation not found."}, 404)
                else:
                    self._json(snap)
                return
            m = re.fullmatch(r"/api/audio/([^/]+)", path)
            if m and re.fullmatch(r"[A-Za-z0-9._-]+\.wav", m.group(1)):
                self._file(OUTPUT / m.group(1), "audio/wav")
                return
            self._json({"error": "Not found"}, 404)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._json({"error": str(e)}, 500)

    def do_POST(self):  # noqa: N802
        try:
            path = unquote(urlparse(self.path).path)
            payload = self._read_json()
            if path == "/api/voices":
                self._json({"voice": save_voice(payload)})
                return
            if path == "/api/generate":
                self._json(start_generation(payload), 202)
                return
            self._json({"error": "Not found"}, 404)
        except ValueError as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._json({"error": str(e)}, 500)

    def do_DELETE(self):  # noqa: N802
        try:
            path = unquote(urlparse(self.path).path)
            m = re.fullmatch(r"/api/voices/(.+)", path)
            if m:
                self._json(delete_voice(m.group(1)))
                return
            self._json({"error": "Not found"}, 404)
        except ValueError as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._json({"error": str(e)}, 500)


def main() -> None:
    VOICES.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)

    threading.Thread(target=load_model, name="model-loader", daemon=True).start()

    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}"
    print(f"Voice clone server running at {url}", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    if os.environ.get("VOICE_CLONE_NO_BROWSER", "").strip().lower() not in ("1", "true", "yes"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping...", flush=True)
        server.shutdown()


if __name__ == "__main__":
    main()
