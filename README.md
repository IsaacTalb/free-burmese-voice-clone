# Free Burmese Voice Clone — VoxCPM2 (local CLI)

Local **Burmese voice-cloning CLI for narration and video-editing workflows**, built on **VoxCPM2** (2B, OpenBMB): clone a voice from a few seconds of audio and save 48 kHz WAV clips into tidy project folders. Runs entirely on your own NVIDIA GPU. The original local web UI is still included if you want it, but the CLI is the main workflow.

- Model: https://huggingface.co/openbmb/VoxCPM2
- Engine: https://github.com/OpenBMB/VoxCPM

> **Status:** local single-user tool. Not a hosted public service.

## Quick start

```powershell
# list saved voices (saved in voices\<name>.wav + .txt)
.\clone.bat --list-voices

# single take -> output\<voice>\2026-12-31_141530.wav
.\clone.bat "မင်္ဂလာပါ ခင်ဗျာ" --voice my-voice

# named take in a project folder -> output\ep1\hook.wav
.\clone.bat "မင်္ဂလာပါ ခင်ဗျာ" --voice my-voice -p ep1 -n hook

# batch: one WAV per clip -> output\ep1\01-hook.wav, 02-body.wav, ...
.\clone.bat -s script.txt --voice my-voice -p ep1

# preview paths and chunk counts without loading the model
.\clone.bat -s script.txt --voice my-voice -p ep1 --dry-run
```

`clone.bat` is just a wrapper around `.\.venv\Scripts\python.exe clone.py`. Using the venv Python directly works the same way:

```powershell
.\.venv\Scripts\python.exe clone.py "မင်္ဂလာပါ ခင်ဗျာ" --voice my-voice -p ep1 -n hook
```

The model loads once per CLI run (~10–40 s) and is reused for every clip in a batch.

## Output layout

By default everything goes under `output\` (change the base with `--out-dir`):

```
output\
  ep1\                              project folder (--project ep1)
    01-hook.wav                     batch clips, numbered in script order
    02-body.wav
    03-body.wav
    manifest.json                   voice, options, text and timing of every clip
  my-voice\                         single takes without --project
    2026-12-31_141530.wav           unnamed take (timestamp)
    hook.wav                        named take (--name hook)
  take1.wav                         explicit path (--out take1.wav)
```

- File names are sanitized for Windows; non-ASCII (including Burmese) is allowed.
- Existing files are **never silently overwritten**: the CLI stops and tells you which files exist. Pass `--overwrite` to replace them. In batch mode, `--overwrite` also removes WAVs from the previous run of that project that are no longer in the script (read from `manifest.json`).
- Batch labels become file names: `[hook]` → `01-hook.wav`. Without a label → `01.wav`, `02.wav`, … Duplicate labels get `-2`, `-3`, … automatically.

### Script file format

`-s script.txt` — UTF-8 text, **one non-empty line = one clip**:

```text
# comments start with '#'
[hook]
မင်္ဂလာပါ ခင်ဗျာ။ ဒီနေ့ ကျွန်တော်တို့ စကားပြောကြမယ်။

[body]
ဒုတိယအပိုင်း စာသား။

[body]
တတိယအပိုင်း စာသား။
```

- `[label]` names the next clip (applied as the file-name suffix).
- Long clips are split internally at sentence boundaries (≤ `--max-chars`, default 90) and joined with `--pause` silence; each line still produces one WAV.
- `manifest.json` in the project folder records the script name, voice, mode, options, each clip's text, duration and elapsed time — handy for aligning clips in a video editor.

## CLI options

| Option | Meaning |
|---|---|
| `"text"` | Single clip text. If omitted, text is read from stdin (pipe-friendly). |
| `-t, --text-file FILE` | Read the whole file as one clip. |
| `-s, --script FILE` | Batch mode: one clip per line (`[label]` names the next clip). |
| `-p, --project NAME` | Project folder: `<out-dir>\<NAME>\`. |
| `-n, --name NAME` | File name for a single clip (without `.wav`). |
| `-o, --out PATH` | Explicit output `.wav` path (single clip only; cannot be combined with `-p` / `-n`). |
| `--out-dir DIR` | Base output folder (default `<project>\output`). |
| `--overwrite` | Replace existing files instead of stopping. |
| `--dry-run` | Print planned paths, text length and chunk counts; do not load the model. |
| `--voice NAME` | Saved voice name (defaults to the only saved voice if there is just one), **or** a path to any audio file: `--voice C:\path\rec.wav`. |
| `--ref-audio FILE` | Explicit reference audio path (same as `--voice <path>`). |
| `--ref-text "..."` | Transcript for the reference audio (overrides `<name>.txt`). |
| `--reference-only` | Ignore the transcript (reference-only cloning). |
| `--list-voices` | List saved voices with duration and cloning mode. |
| `--speed 1.0` | 0.5–2.0, pitch unchanged (ffmpeg `atempo`). |
| `--pause 0.2` | Seconds of silence between internal chunks, 0–2. |
| `-e, --emotion "..."` (`--control`) | Style hint, e.g. `"calm, soft tone"`. Switches that run to reference-only mode (VoxCPM2 control instructions require no transcript). |
| `--preset NAME` | Choose one of 27 named delivery styles. Use instead of a custom `--emotion` hint. |
| `--list-presets` | List all preset IDs without loading VoxCPM2. |
| `--cfg 2.0` | CFG guidance 0.1–10 (lower to ~1.5–1.6 if noisy). |
| `--steps 10` | Diffusion steps 1–100. |
| `--seed 42` | Whole number for reproducible takes, or `random` (default `42`). |
| `--max-chars 90` | Max characters per synthesis chunk, 20–200. |

### Expressive speech presets

Choose a preset in the local UI, or use the same named preset in the CLI:

```powershell
.\clone.bat --list-presets
.\clone.bat "မင်္ဂလာပါ ခင်ဗျာ" --voice my-voice --preset podcast
.\clone.bat "မင်းဘာလုပ်နေတာလဲ။" --voice my-voice --preset angry -p scene1 -n reaction
.\clone.bat -s script.txt --voice my-voice --preset storyteller -p ep1
```

- **Narration:** natural, calm, podcast, storyteller, documentary, news, explainer, cinematic.
- **Emotion:** happy, excited, sad, heartbroken, angry, aggressive, furious, fearful, surprised.
- **Character and comedy:** suspense, playful, sarcastic, deadpan, villain.
- **Vocal delivery:** whisper, shout, laughing, crying, breathless.

These are model control hints; the same saved voice and model are used. Laughing, crying, shouting and other nonverbal delivery are best-effort and may not sound as intended. A preset is not a separate sound effect or engine. Select Natural / Hi-Fi (or clear the hint) for the closest reference likeness. All speed/pause/seed settings remain independent. Existing `--emotion "custom hint"` and batch scripts remain compatible. Each batch manifest records the selected preset and actual hint.

### Cloning modes (automatic)

- Voice has a transcript and no emotion/style hint → **Hi-Fi cloning** (`prompt_wav_path` + `prompt_text` + `reference_wav_path`), best similarity.
- No transcript, or an emotion/style hint is set → **reference-only** (`reference_wav_path`), still clones the timbre. VoxCPM2 control instructions only work in this mode, so an emotion hint disables the transcript for that run.

### Voice samples

Saved voices live in `voices\<name>.wav` + optional `voices\<name>.txt` (transcript). You can add them in the web UI (below), or simply drop a WAV/audio file into `voices\` and pass `--voice <name>`; adding a matching `.txt` enables Hi-Fi mode. For a one-off voice, pass any audio file path directly with `--voice` / `--ref-audio` and optionally `--ref-text`.

## Requirements & install

| | |
|---|---|
| OS | Windows 10/11 (`.bat` launchers are Windows-only; `clone.py` / `server.py` are plain Python and work elsewhere) |
| GPU | NVIDIA GPU with **≥ 8 GB VRAM**, recent driver (tested on RTX 5070 Ti Laptop 12 GB) |
| Python | **3.12** |
| Disk | ~12 GB free (`.venv` ≈ 5.7 GB + model ≈ 5 GB) |
| Internet | Needed only for the first install (packages + model download) |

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

## Optional web UI

The original local web UI is still available for recording/uploading voices, previewing takes and using the live progress view.

Double-click **`start-ui.bat`** (or `.\.venv\Scripts\python.exe server.py`) → opens `http://127.0.0.1:7860`.

- Record 10–30 s of your voice or upload a file, enter a Name and the exact Transcript, then **Save voice** — stored in `voices\<name>.wav` + `.txt`.
- Type Burmese text, adjust optional Speed / Pause / one of 27 grouped emotion presets / custom hint / Advanced controls, then **Generate speech**. Results are saved to `output\` and play in the built-in player.
- First launch loads the model (roughly 10–40 s; the pill turns **Ready**).
- The server binds to `127.0.0.1` only. `VOICE_CLONE_PORT` changes the port; `VOICE_CLONE_NO_BROWSER=1` stops it opening the browser.

The UI and the CLI share the same voices, engine and generation modes.

## HTTP API (optional)

Base URL: `http://127.0.0.1:7860`

- `GET /api/status` → `{ready, loading, error, ...}`
- `GET /api/presets` → `{presets: [{id, group, label, control}]}`; use a named preset for generation.
- `GET /api/voices` → `{voices: [{name, duration, has_transcript}]}`
- `POST /api/voices` `{name, transcript, audio: dataURL}` → save/overwrite a voice
- `DELETE /api/voices/<name>` → delete a voice
- `GET /api/voices/<name>/audio` → play the reference (supports HTTP Range)
- `POST /api/generate` `{text, voice, speed?, pause?, preset?, control?, cfg_value?, inference_timesteps?, seed?, max_chars?}` → `202 {job_id, state, chunks}`
- `GET /api/jobs/<job_id>` → `{id, state, phase, message, percent, chunks, chunks_done, chunk, chunk_audio, elapsed, error, result}`
- `GET /api/audio/<file>` → generated WAV (supports HTTP Range)

Generated files keep their timestamped server names (`clone-YYYYMMDD-HHMMSS-xxxx.wav`). For video editing, use the CLI so outputs get project/clip names and a manifest.

## Project structure

```
free-burmese-voice-clone\
├─ clone.py             CLI — single takes, named takes, batch scripts, manifest
├─ clone.bat            CLI launcher (uses .venv)
├─ engine.py            shared generation engine (chunking loop, controls, speed, WAV join)
├─ server.py            optional HTTP server + JSON API + background generation jobs
├─ static\              optional web UI: index.html, style.css, app.js (no build step)
├─ audio_utils.py       ffmpeg decoding (m4a/webm/ogg/mp3/wav → 24 kHz mono wav) + atempo speed
├─ text_utils.py        sentence-aware chunking + control-instruction helper
├─ voice_presets.py     shared named presets for CLI and web UI
├─ download_model.py    downloads openbmb/VoxCPM2 → models\VoxCPM2
├─ setup.bat            one-time installer (.venv + packages + model)
├─ start-ui.bat         start the optional local UI (opens the browser)
├─ requirements.txt     pinned package versions (torch 2.9.1+cu128, voxcpm 2.0.3, ...)
├─ docs\preview.png     UI screenshot
├─ LICENSE              MIT (app code)
├─ models\VoxCPM2\      model weights (~5 GB)        — NOT in git, fetched by download_model.py
├─ voices\              saved voices: <name>.wav + <name>.txt — NOT in git (private)
├─ output\              generated WAVs / project folders — NOT in git
├─ logs\                optional local logs           — NOT in git
└─ .venv\               Python 3.12 env               — NOT in git, created by setup.bat
```

> Your recordings in `voices\` (and `reference\`) are personal data and are git-ignored — never commit them.

## Stability tips (VoxCPM2)

- Long text is split at sentence endings into **≤ 90 char** chunks and joined with 0.2 s pauses — the model is much more stable on short segments than on long paragraphs. For video sync, shorter script lines give you more control; use `[label]`s.
- Reference audio: clean, **5–30 s**, same mic you'll use; no music or room noise. Noisy reference → wrong timbre.
- If output sounds buzzy/noisy, lower **CFG** to 1.5–1.6. If it ignores parts of the text, raise it toward 2.2–2.5.
- Full transcript + audio (Hi-Fi) is the most faithful mode. Make sure the transcript matches the recording exactly.
- Punctuation matters: `။` / `.` / `?` give sentence pauses; commas give shorter pauses.
- Very short inputs under ~1 s can sound weak — write at least a short sentence.
- Keep `denoise=False` (the denoiser runs at 16 kHz and can change the voice); only use it for noisy recordings.
- GPU memory: ~8 GB needed for inference; close heavy games/apps if you hit OOM.

## Troubleshooting

- **`No .venv found`** — run `setup.bat` first.
- **Model loading fails** — `models\VoxCPM2` may be missing or corrupt; run `.\.venv\Scripts\python.exe download_model.py`.
- **Existing files error** — pass `--overwrite`, or pick a new `-p` project / `-n` name / `--out-dir`.
- **`CUDA out of memory`** — close other GPU apps; the model needs ~8 GB VRAM.
- **`torch` installed without CUDA / no GPU found** — reinstall with the CUDA index: `.\.venv\Scripts\python.exe -m pip install --extra-index-url https://download.pytorch.org/whl/cu128 -r requirements.txt`.
- **Garbled text** — make sure text and script files are Unicode Burmese (not Zawgyi) and saved as UTF-8; the reference transcript must match the audio.
- **Microphone does not record (web UI)** — allow microphone permission in the browser; `http://127.0.0.1` counts as secure in Chrome/Edge.
- **Port 7860 busy (web UI)** — set `VOICE_CLONE_PORT=7870` before starting.

## Credits & license

- **VoxCPM2** and its components: © OpenBMB, Apache-2.0 (commercial use allowed). Model weights are not included in this repo.
- **This app's code:** MIT — see [LICENSE](LICENSE).

**Ethics:** clone your own voice, or voices you have permission to clone. Label AI-generated speech where it could be mistaken for a real recording. Voice recordings are personal data — keep `voices\` out of git and out of public folders.


### Offline verification

Run `python -m unittest discover -s tests -v` and `node --check static/app.js`. These tests check preset resolution, natural/Hi-Fi mode, old custom hints, CLI dry runs and API response without loading any model or private voice samples. Real emotions and voice likeness should be auditioned on your own local GPU.
