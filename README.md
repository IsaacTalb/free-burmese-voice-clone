# Free Burmese Voice Clone — VoxCPM2 (local)

Local voice-cloning web app for **Burmese**, built on **VoxCPM2** (2B, OpenBMB): zero-shot voice cloning from a few seconds of audio, 48 kHz output, running entirely on your own NVIDIA GPU.

- Model: https://huggingface.co/openbmb/VoxCPM2
- Engine: https://github.com/OpenBMB/VoxCPM

> **Status:** this stage is **for local usage only** — a single-user app on `http://127.0.0.1:7860` with no login.
> A public web-app version (Cloudflare frontend + GPU backend) is planned; see [Roadmap](#roadmap).

<img src="docs/preview.png" width="420" alt="Voice Clone web UI" align="right">

A small, dependency-free **local web server + minimalist HTML/CSS/JS UI** — no Gradio, no build step, no framework.

## Features

- **Cloning from a few seconds of audio** — record in the browser or upload a file; voices are saved locally.
- **Burmese UI flow** with automatic chunking of long text (sentence-aware, ≤ 90 chars per chunk).
- **Optional generation controls** (leave them untouched to keep the defaults):
  - Speed 0.5×–2× (pitch preserved, ffmpeg `atempo`)
  - Pause between sentences 0–2 s
  - Emotion / style hint + presets (VoxCPM2 control instruction)
  - Advanced: CFG guidance, diffusion steps, seed
- **Live progress** — generation runs as a background job; the UI shows chunk, percent and elapsed time streamed from the model.
- **Custom audio player** — centered play/pause button, seek bar, current/total time, download.
- **Voice previews** with play/pause toggle, **centered dialog** for errors and delete confirmation (no browser pop-ups).
- **Light / dark theme**, responsive layout, no external assets.

<br clear="right">

## Requirements

| | |
|---|---|
| OS | Windows 10/11 (the `.bat` launchers are Windows-only; `server.py` itself is plain Python) |
| GPU | NVIDIA GPU with **≥ 8 GB VRAM**, recent driver (tested on RTX 5070 Ti Laptop 12 GB) |
| Python | **3.12** |
| Disk | ~12 GB free (`.venv` ≈ 5.7 GB + model ≈ 5 GB) |
| Browser | Recent Chrome / Edge / Firefox |
| Internet | Needed only for the first install (packages + model download) |

## Install (one time)

```bat
git clone https://github.com/IsaacTalb/free-burmese-voice-clone.git
cd free-burmese-voice-clone
setup.bat
```

`setup.bat` creates `.venv`, installs `requirements.txt` (PyTorch CUDA 12.8 + `voxcpm` + deps), and downloads the VoxCPM2 weights into `models\VoxCPM2` (~5 GB).

<details>
<summary>Manual install (same steps as setup.bat)</summary>

```powershell
git clone https://github.com/IsaacTalb/free-burmese-voice-clone.git
cd free-burmese-voice-clone
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --extra-index-url https://download.pytorch.org/whl/cu128 -r requirements.txt
.\.venv\Scripts\python.exe download_model.py
```

</details>

## Run

Double-click **`start-ui.bat`** (or `.\.venv\Scripts\python.exe server.py`) → opens `http://127.0.0.1:7860`.

First launch loads the model (roughly 10–40 s; the pill in the top-right turns **Ready**). The page works immediately and disables **Generate** until the model is loaded.

| Environment variable | Default | Purpose |
|---|---|---|
| `VOICE_CLONE_PORT` | `7860` | HTTP port |
| `VOICE_CLONE_NO_BROWSER` | unset | Set to `1` to stop the server from opening the browser automatically |

The server binds to `127.0.0.1` only (not reachable from your network).

## Use

1. **Voices** (left panel):
   - **Record** 10–30 s of your voice (auto-stops at 30 s) **or Upload** an audio file.
   - Enter a **Name** (e.g. `my-voice`) and the **Transcript** — the exact words you said, in Unicode Burmese.
   - **Save voice**. It is stored in `voices\<name>.wav` + `.txt` and stays there for future sessions.
   - Select a voice by clicking it. **▶ / ❚❚** previews it, **✕** deletes it (with confirmation).
2. **Script** (right panel): type any new Burmese text → **Generate speech**.
   - While generating, a progress card shows the current chunk, percent and elapsed time.
   - **Voice options** (all optional — leave them alone for the defaults):
     - **Speed** 0.5×–2× (tempo only, pitch unchanged; applied with ffmpeg `atempo`).
     - **Pause between sentences** 0–2 s (silence inserted where long text is split into chunks; default 0.2 s).
     - **Emotion / style**: free text or a preset chip (Happy, Calm, Sad, Excited, Serious, Whisper), passed to VoxCPM2 as a control instruction, e.g. `(cheerful, warm and happy tone)`. Leave empty for natural delivery.
     - **Advanced**: CFG guidance, diffusion steps, seed (empty = random; set a number to reproduce a take), **Reset to defaults**.
3. The result plays in a custom player (center **play/pause** button, seek bar, current/total time). **Download WAV** saves the 48 kHz file from `output\`.
4. Errors and delete confirmations use a centered on-page dialog instead of browser pop-ups.

Cloning mode is automatic:

- Voice has a transcript and no emotion/style hint → **Hi-Fi cloning** (`prompt_wav_path` + `prompt_text` + `reference_wav_path`), best similarity.
- No transcript, or an emotion/style hint is set → **reference-only** (`reference_wav_path`), still clones the timbre. VoxCPM2 control instructions only work in this mode, so setting one switches that take to reference-only cloning (the transcript is not used for that take).

## CLI

```powershell
.\.venv\Scripts\python.exe clone.py --list-voices
.\.venv\Scripts\python.exe clone.py "မင်္ဂလာပါ ခင်ဗျာ" --voice my-voice
.\.venv\Scripts\python.exe clone.py --text-file script.txt --voice my-voice --out output\take1.wav
```

Useful flags: `--max-chars 90` (default), `--cfg 2.0` (lower to ~1.5–1.6 if noisy), `--steps 10`, `--seed 42`, `--reference-only`, `--ref-audio <file>` + `--ref-text "<transcript>"`.

> The CLI uses Hi-Fi / reference-only modes only (no speed, pause or emotion controls); those are available in the web UI and HTTP API.

## Project structure

```
free-burmese-voice-clone\
├─ server.py            HTTP server + JSON API + background generation jobs
├─ static\              UI: index.html, style.css, app.js (no build step)
├─ audio_utils.py       ffmpeg decoding (m4a/webm/ogg/mp3/wav → 24 kHz mono wav) + atempo speed
├─ text_utils.py        sentence-aware chunking + control-instruction helper
├─ clone.py             CLI (same voices, same engine)
├─ download_model.py    downloads openbmb/VoxCPM2 → models\VoxCPM2
├─ setup.bat            one-time installer (.venv + packages + model)
├─ start-ui.bat         start the local UI (opens the browser)
├─ requirements.txt     pinned package versions (torch 2.9.1+cu128, voxcpm 2.0.3, ...)
├─ docs\preview.png     UI screenshot
├─ LICENSE              MIT (app code)
├─ models\VoxCPM2\      model weights (~5 GB)        — NOT in git, fetched by download_model.py
├─ voices\              saved voices: <name>.wav + <name>.txt — NOT in git (private)
├─ output\              generated wav files           — NOT in git
├─ logs\                optional local logs           — NOT in git
└─ .venv\               Python 3.12 env               — NOT in git, created by setup.bat
```

> Your recordings in `voices\` (and `reference\`) are personal data and are git-ignored — never commit them.

## HTTP API

Base URL: `http://127.0.0.1:7860`

- `GET /api/status` → `{ready, loading, error, ...}`
- `GET /api/voices` → `{voices: [{name, duration, has_transcript}]}`
- `POST /api/voices` `{name, transcript, audio: dataURL}` → save/overwrite a voice
- `DELETE /api/voices/<name>` → delete a voice
- `GET /api/voices/<name>/audio` → play the reference (supports HTTP Range)
- `POST /api/generate` `{text, voice, speed?, pause?, control?, cfg_value?, inference_timesteps?, seed?, max_chars?}` → `202 {job_id, state, chunks}`; validation errors return `400 {error}`
  - defaults: `speed=1.0` (0.5–2.0), `pause=0.2` s (0–2.0), `control=""` (emotion/style hint, max 200 chars), `cfg_value=2.0` (0.1–10.0), `inference_timesteps=10` (1–100), `seed` empty = random, `max_chars=90` (20–200)
- `GET /api/jobs/<job_id>` → `{id, state, phase, message, percent, chunks, chunks_done, chunk, chunk_audio, elapsed, error, result}`
  - `state`: `queued` / `running` / `done` / `error`; `result` (when done): `{url, filename, duration, elapsed, chunks, mode, voice, sample_rate, options}`; `mode`: `hifi` / `reference` / `control`
  - progress is streamed chunk-by-chunk from the model (percent updates continuously while each chunk is synthesized); poll every ~250 ms
- `GET /api/audio/<file>` → generated WAV (supports HTTP Range requests, so audio players can seek)

Quick example:

```powershell
$job = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:7860/api/generate -ContentType "application/json; charset=utf-8" -Body (@{ text = "မင်္ဂလာပါ ခင်ဗျာ"; voice = "my-voice" } | ConvertTo-Json)
do { Start-Sleep -Milliseconds 400; $s = Invoke-RestMethod "http://127.0.0.1:7860/api/jobs/$($job.job_id)" } while ($s.state -in "queued", "running")
$s.result
```

## Stability tips (VoxCPM2)

- Long text is split at sentence endings into **≤ 90 char** chunks and joined with 0.2 s pauses — the model is much more stable on short segments than on long paragraphs.
- Reference audio: clean, **5–30 s**, same mic you'll use; no music or room noise. Noisy reference → wrong timbre.
- If output sounds buzzy/noisy, lower **CFG** to 1.5–1.6. If it ignores parts of the text, raise it toward 2.2–2.5.
- Full transcript + audio (Hi-Fi) is the most faithful mode. Make sure the transcript matches the recording exactly.
- Punctuation matters: `။` / `.` / `?` give sentence pauses; commas give shorter pauses.
- Very short inputs under ~1 s can sound weak — write at least a short sentence.
- Keep `denoise=False` (the denoiser runs at 16 kHz and can change the voice); only use it for noisy recordings.
- GPU memory: ~8 GB needed for inference; close heavy games/apps if you hit OOM.

## Troubleshooting

- **Pill stuck on “Loading model…”** — look at the console window; the first load reads the 5 GB checkpoint. If it shows **Model error**, hover the pill for the message (usually a missing/corrupt weight file → run `download_model.py` again).
- **`No .venv found` when starting** — run `setup.bat` first.
- **`CUDA out of memory`** — close other GPU apps; the model needs ~8 GB VRAM.
- **`torch` installed without CUDA / no GPU found** — reinstall with the CUDA index: `.\.venv\Scripts\python.exe -m pip install --extra-index-url https://download.pytorch.org/whl/cu128 -r requirements.txt`.
- **Microphone does not record** — allow microphone permission in the browser; `http://127.0.0.1` counts as secure in Chrome/Edge.
- **Port 7860 busy** — set `VOICE_CLONE_PORT=7870` before starting (`set VOICE_CLONE_PORT=7870` then `start-ui.bat`).
- **Garbled text** — make sure the text is Unicode Burmese (not Zawgyi) and the reference transcript matches the audio.

## Roadmap

- **Now (this repo):** local single-user app. Free, private, runs on your own GPU.
- **Next:** public web app — static frontend on Cloudflare Pages, GPU inference on a serverless GPU host (e.g. Modal) with auth/rate limits, per-session voices, and no shared global voice folder.
  - Note: Google Colab and Kaggle notebooks are **not** valid public backends — their terms forbid web-service/tunnel hosting and accounts can be banned. They are fine only for personal experiments.

## Credits & license

- **VoxCPM2** and its components: © OpenBMB, Apache-2.0 (commercial use allowed). Model weights are not included in this repo.
- **This app's code:** MIT — see [LICENSE](LICENSE).

**Ethics:** clone your own voice, or voices you have permission to clone. Label AI-generated speech where it could be mistaken for a real recording. Voice recordings are personal data — keep `voices\` out of git and out of public folders.
