#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VoxCPM2 Burmese voice-cloning CLI — made for narration / video-editing workflows.

Output layout (default base folder: <project>\\output, change with --out-dir):

    output\\
      <project>\\                        project folder (--project NAME)
        01-hook.wav                     batch clips, numbered in script order
        02-body.wav
        03.wav
        manifest.json                   voice, options, text and durations of every clip
      <voice>\\                          single takes without --project
        2026-12-31_141530.wav           unnamed take (timestamp)
        intro.wav                       named take (--name intro)

Examples:
    # one take -> output\\<voice>\\2026-12-31_141530.wav
    python clone.py "မင်္ဂလာပါ ခင်ဗျာ" --voice my-voice

    # one named take inside a project folder -> output\\ep1\\hook.wav
    python clone.py "မင်္ဂလာပါ ခင်ဗျာ" --voice my-voice -p ep1 -n hook

    # batch: one clip per line -> output\\ep1\\01-hook.wav, 02-body.wav, ...
    python clone.py -s script.txt --voice my-voice -p ep1

    # script file format: '#' comment, '[label]' names the next clip, any other
    # non-empty line is one clip:
    #     [hook]
    #     မင်္ဂလာပါ ခင်ဗျာ။ ...
    #     [body]
    #     ဒီနေ့ နေရောင်လေးက ...

    # options (all optional)
    python clone.py -s script.txt --voice my-voice --speed 1.15 --pause 0.4 \\
        --emotion "calm, soft and gentle tone" --seed 42

    python clone.py --list-voices
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from voice_presets import CONTROL_MAX, PRESETS, PRESET_IDS, resolve_control

ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT / "models" / "VoxCPM2"
VOICES_DIR = ROOT / "voices"
OUT_DIR = ROOT / "output"
MANIFEST = "manifest.json"

TEXT_MAX = 10000
MODE_LABELS = {"hifi": "hi-fi", "control": "control", "reference": "reference"}


# --------------------------------------------------------------------------- voices
def list_voices() -> list[str]:
    return sorted(p.stem for p in VOICES_DIR.glob("*.wav"))


def voice_paths(name: str) -> tuple[Path, Path]:
    return VOICES_DIR / f"{name}.wav", VOICES_DIR / f"{name}.txt"


def resolve_voice(args: argparse.Namespace, ap: argparse.ArgumentParser) -> dict:
    """Return {display, wav, transcript} for --voice / --ref-audio / the single saved voice."""
    ref = (args.ref_audio or args.voice or "").strip()
    if not ref:
        names = list_voices()
        if len(names) == 1:
            ref = names[0]
        elif not names:
            ap.error("No saved voices found. Add one in the web UI, or pass --voice path\\to\\recording.wav")
        else:
            ap.error("Choose a voice with --voice. Saved voices: " + ", ".join(names))

    path = Path(ref).expanduser()
    if path.is_file():
        wav = path.resolve()
        display = wav.stem
    else:
        if args.ref_audio:
            ap.error(f"Reference audio not found: {ref}")
        if re.search(r'[\\/:*?"<>|]', ref):
            ap.error(f"Invalid voice name: {ref!r}")
        wav, _ = voice_paths(ref)
        if not wav.is_file():
            ap.error(
                f"Voice '{ref}' not found. Saved voices: {', '.join(list_voices()) or '(none)'}\n"
                "Pass a path to an audio file to use a custom recording instead."
            )
        display = ref

    transcript = ""
    txt = wav.with_suffix(".txt")
    if txt.is_file():
        transcript = txt.read_text(encoding="utf-8-sig").strip()
    if args.ref_text:
        transcript = args.ref_text.strip()
    if args.reference_only:
        transcript = ""
    return {"display": display, "wav": wav, "transcript": transcript}


# --------------------------------------------------------------------------- naming
def safe_name(value: str, fallback: str = "clip") -> str:
    """Turn arbitrary text into a Windows-safe file/folder name."""
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", (value or "").strip())
    value = re.sub(r"\s+", "-", value)
    value = re.sub(r"-{2,}", "-", value).strip("-._ ")
    value = value.rstrip(".")
    return value[:60] or fallback


def parse_script(path: Path) -> list[dict]:
    """Parse a script file into clips: one non-empty line per clip.

    - lines starting with '#' are comments
    - a line like '[intro]' sets the label (file-name suffix) of the next clip
    """
    clips: list[dict] = []
    pending: str | None = None
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.fullmatch(r"\[([^\[\]]+)\]", line)
        if m:
            pending = m.group(1).strip() or None
            continue
        clips.append({"label": pending, "text": line})
        pending = None
    return clips


def plan_single(args: argparse.Namespace, voice: dict) -> tuple[Path, Path]:
    """Return (file, folder) for a single clip."""
    base = Path(args.out_dir).expanduser().resolve()
    if args.out:
        target = Path(args.out).expanduser().resolve()
        if target.suffix.lower() != ".wav":
            target = target.with_suffix(".wav")
        return target, target.parent
    folder = base / (safe_name(args.project) if args.project else safe_name(voice["display"]))
    if args.name:
        return folder / f"{safe_name(args.name)}.wav", folder
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    return folder / f"{stamp}.wav", folder


def plan_batch(args: argparse.Namespace, script_path: Path, clips: list[dict]) -> tuple[Path, list[dict]]:
    """Return (folder, planned clips) where each clip has index, file and path."""
    base = Path(args.out_dir).expanduser().resolve()
    folder = base / (safe_name(args.project) if args.project else safe_name(script_path.stem, "script"))
    width = max(2, len(str(len(clips))))
    used: set[str] = set()
    planned: list[dict] = []
    for i, clip in enumerate(clips, 1):
        label = clip.get("label")
        stem = f"{i:0{width}d}"
        if label:
            clean = re.sub(r"^\d+[-_ ]+", "", safe_name(label, ""))
            if clean:
                stem = f"{stem}-{clean}"
        candidate = f"{stem}.wav"
        k = 2
        while candidate.lower() in used:
            candidate = f"{stem}-{k}.wav"
            k += 1
        used.add(candidate.lower())
        planned.append({**clip, "index": i, "file": candidate, "path": folder / candidate})
    return folder, planned


def stale_manifest_files(folder: Path, keep: set[str]) -> list[Path]:
    """Files listed in an existing manifest that are not part of the new batch."""
    manifest = folder / MANIFEST
    if not manifest.is_file():
        return []
    try:
        old = json.loads(manifest.read_text(encoding="utf-8"))
    except Exception:
        return []
    stale: list[Path] = []
    for entry in old.get("clips", []) if isinstance(old, dict) else []:
        name = entry.get("file") if isinstance(entry, dict) else None
        if isinstance(name, str) and name not in keep and re.fullmatch(r"[^/\\]+\.wav", name):
            p = folder / name
            if p.is_file():
                stale.append(p)
    return stale


# --------------------------------------------------------------------------- progress
class ProgressPrinter:
    """Single updating line on an interactive terminal; silent when piped."""

    def __init__(self, prefix: str = "") -> None:
        self.tty = sys.stdout.isatty()
        self.prefix = prefix
        self.open = False

    def __call__(self, fields: dict) -> None:
        if not self.tty:
            return
        msg = fields.get("message") or f"Chunk {fields.get('chunk', 1)}…"
        pct = fields.get("percent")
        line = self.prefix + msg
        if isinstance(pct, (int, float)) and fields.get("phase") == "generating":
            line += f" {pct:.0f}%"
        sys.stdout.write("\r" + line[:100].ljust(100))
        sys.stdout.flush()
        self.open = True

    def close(self) -> None:
        if self.open:
            sys.stdout.write("\r" + " " * 100 + "\r")
            sys.stdout.flush()
            self.open = False


# --------------------------------------------------------------------------- CLI
EPILOG = """\
examples:
  clone.py "မင်္ဂလာပါ ခင်ဗျာ" --voice my-voice
  clone.py "မင်္ဂလာပါ ခင်ဗျာ" --voice my-voice -p ep1 -n hook
  clone.py -s script.txt --voice my-voice -p ep1
  clone.py -s script.txt --voice my-voice --speed 1.15 --emotion "calm, soft tone"
  clone.py --list-voices

script file: '#' starts a comment, '[label]' names the next clip,
every other non-empty line is one clip (one WAV per line).
"""


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="clone.py",
        description="VoxCPM2 Burmese voice cloning for narration / video-editing workflows.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    src = ap.add_argument_group("text")
    src.add_argument("text", nargs="?", help="Text to speak (single clip).")
    src.add_argument("-s", "--script", help="Batch mode: script file, one clip per line ('[label]' lines name clips).")
    src.add_argument("-t", "--text-file", help="Read the whole file as one clip.")

    out = ap.add_argument_group("output")
    out.add_argument("-p", "--project", help="Project folder: <out-dir>\\<project>\\")
    out.add_argument("-n", "--name", help="File name for a single clip (without .wav).")
    out.add_argument("-o", "--out", help="Explicit output .wav path (single clip only).")
    out.add_argument("--out-dir", default=str(OUT_DIR), help="Base output folder (default: <project>\\output).")
    out.add_argument("--overwrite", action="store_true", help="Replace existing files instead of stopping.")
    out.add_argument("--dry-run", action="store_true", help="Show the files that would be written; do not generate.")

    voice = ap.add_argument_group("voice")
    voice.add_argument("--voice", help="Saved voice name, or path to an audio file (default: the only saved voice).")
    voice.add_argument("--ref-audio", help="Reference audio file (same as --voice <path>).")
    voice.add_argument("--ref-text", help="Transcript of the reference audio (overrides the saved .txt).")
    voice.add_argument("--reference-only", action="store_true", help="Ignore the transcript (reference-only cloning).")
    voice.add_argument("--list-voices", action="store_true", help="List saved voices and exit.")

    gen = ap.add_argument_group("generation options")
    gen.add_argument("--speed", type=float, default=1.0, help="Speed 0.5-2.0, pitch unchanged (default 1.0).")
    gen.add_argument("--pause", type=float, default=0.2, help="Silence between chunks in seconds, 0-2 (default 0.2).")
    gen.add_argument("-e", "--emotion", "--control", dest="control", default="",
                     help="Emotion / style hint, e.g. 'calm, soft tone' (switches to reference-only mode).")
    gen.add_argument("--preset", choices=PRESET_IDS, help="Named speech delivery preset; use --list-presets to see options.")
    gen.add_argument("--list-presets", action="store_true", help="List delivery presets without loading the model.")
    gen.add_argument("--cfg", type=float, default=2.0, help="CFG guidance 0.1-10 (default 2.0; 1.5-1.6 if noisy).")
    gen.add_argument("--steps", type=int, default=10, help="Diffusion steps 1-100 (default 10).")
    gen.add_argument("--seed", default="42", help="Whole number for reproducible takes, or 'random' (default 42).")
    gen.add_argument("--max-chars", type=int, default=90, help="Max characters per synthesis chunk, 20-200 (default 90).")
    return ap


def _check(ap: argparse.ArgumentParser, label: str, value: float, lo: float, hi: float) -> None:
    if not (lo <= value <= hi):
        ap.error(f"{label} must be between {lo:g} and {hi:g} (got {value:g}).")


def read_options(args: argparse.Namespace, ap: argparse.ArgumentParser) -> dict:
    _check(ap, "--speed", args.speed, 0.5, 2.0)
    _check(ap, "--pause", args.pause, 0.0, 2.0)
    _check(ap, "--cfg", args.cfg, 0.1, 10.0)
    _check(ap, "--steps", args.steps, 1, 100)
    _check(ap, "--max-chars", args.max_chars, 20, 200)

    try:
        control = resolve_control(args.preset, args.control or "")
    except ValueError as exc:
        ap.error(str(exc))
    control = re.sub(r"[()\r\n]+", " ", control)
    control = re.sub(r"\s+", " ", control).strip()
    if len(control) > CONTROL_MAX:
        ap.error(f"--emotion is too long (max {CONTROL_MAX} characters).")

    raw_seed = str(args.seed).strip()
    if raw_seed.lower() in ("random", "none", ""):
        seed = None
    else:
        try:
            seed = int(raw_seed)
        except ValueError:
            ap.error("--seed must be a whole number, or 'random'.")

    return {
        "speed": args.speed,
        "pause": args.pause,
        "control": control,
        "preset": args.preset,
        "cfg": args.cfg,
        "steps": args.steps,
        "seed": seed,
        "max_chars": args.max_chars,
    }


def print_voices() -> None:
    from audio_utils import audio_duration

    names = list_voices()
    if not names:
        print("No saved voices yet. Add one in the web UI, or pass --voice path\\to\\recording.wav")
        return
    print(f"Saved voices in {VOICES_DIR}:")
    width = max(len(n) for n in names)
    for name in names:
        wav, txt = voice_paths(name)
        try:
            dur = f"{audio_duration(wav):5.1f}s"
        except Exception:
            dur = "  ?  "
        has_txt = txt.is_file() and bool(txt.read_text(encoding="utf-8-sig").strip())
        mode = "hi-fi (transcript)" if has_txt else "reference-only (no transcript)"
        print(f"  {name:<{width}}  {dur}  {mode}")
    print("\nUse --voice NAME, or --voice path\\to\\audio.wav for any recording.")


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    ap = build_parser()
    args = ap.parse_args(argv)

    if args.list_presets:
        for row in PRESETS:
            print(f"{row['id']:<15} {row['group']}: {row['label']}")
        return 0

    if args.list_voices:
        print_voices()
        return 0

    opts = read_options(args, ap)
    from text_utils import chunk_text

    # ---- plan output(s) ----------------------------------------------------
    batch = bool(args.script)
    if batch:
        if args.text or args.text_file or args.out or args.name:
            ap.error("--script cannot be combined with text, --text-file, --out or --name.")
        script_path = Path(args.script).expanduser()
        if not script_path.is_file():
            ap.error(f"Script file not found: {script_path}")
        raw_clips = parse_script(script_path)
        if not raw_clips:
            ap.error(f"No clips found in {script_path} (put one clip per non-empty line).")
        for i, clip in enumerate(raw_clips, 1):
            if len(clip["text"]) > TEXT_MAX:
                ap.error(f"Clip {i} is too long ({len(clip['text']):,} chars; max {TEXT_MAX:,}).")
        folder, planned = plan_batch(args, script_path, raw_clips)
        existing = [c["path"] for c in planned if c["path"].exists()]
        if existing and not args.overwrite:
            ap.error(
                f"{folder} already contains {len(existing)} of these clip file(s):\n  "
                + "\n  ".join(str(p) for p in existing[:5])
                + "\nUse --overwrite to replace them in place, or choose another --project / --out-dir."
            )
    else:
        if args.text and args.text_file:
            ap.error("Pass text as an argument or --text-file, not both.")
        if args.text_file:
            tp = Path(args.text_file).expanduser()
            if not tp.is_file():
                ap.error(f"Text file not found: {tp}")
            text = tp.read_text(encoding="utf-8-sig")
        elif args.text:
            text = args.text
        elif not sys.stdin.isatty():
            text = sys.stdin.read()
        else:
            ap.error('No text given. Pass "text", --script FILE, --text-file FILE, or pipe text on stdin.')
        text = text.strip()
        if not text:
            ap.error("Text is empty.")
        if len(text) > TEXT_MAX:
            ap.error(f"Text is too long ({len(text):,} chars; max {TEXT_MAX:,}).")
        chunks = chunk_text(text, opts["max_chars"])
        if not chunks:
            ap.error("Text is empty.")
        if args.out and (args.project or args.name):
            ap.error("Use --out on its own, or --project / --name (not both).")
        voice = resolve_voice(args, ap)
        target, folder = plan_single(args, voice)
        if target.exists() and not args.overwrite:
            ap.error(f"{target} already exists. Use --overwrite, or pick another --name / --project / --out.")

    if batch:
        voice = resolve_voice(args, ap)

    # ---- dry run -----------------------------------------------------------
    if args.dry_run:
        print("Dry run — nothing generated.")
        print(f"Delivery: {opts['preset'] or ('custom' if opts['control'] else 'natural')}")
        if opts["control"]: print(f"  Hint: {opts['control']}")
        if batch:
            from engine import synthesis_mode

            mode = MODE_LABELS[synthesis_mode(voice["transcript"], opts["control"])]
            print(f"Project: {folder}  (voice: {voice['display']}, {mode}, {len(planned)} clips)")
            for c in planned:
                ch = chunk_text(c["text"], opts["max_chars"])
                label = f" [{c['label']}]" if c.get("label") else ""
                print(f"  {c['path']}  ({len(c['text'])} chars, {len(ch)} chunk(s)){label}")
        else:
            from engine import synthesis_mode

            mode = MODE_LABELS[synthesis_mode(voice["transcript"], opts["control"])]
            print(f"Voice: {voice['display']}  ({mode})")
            print(f"  {target}  ({len(text)} chars, {len(chunks)} chunk(s))")
        return 0

    # ---- load model once ---------------------------------------------------
    from engine import load_model, synthesis_mode, synthesize

    t_load = time.time()
    print("Loading VoxCPM2 model ...", flush=True)
    try:
        model = load_model(MODEL_DIR)
    except Exception as e:  # noqa: BLE001
        raise SystemExit(
            f"Could not load the model: {e}\n"
            "If models\\VoxCPM2 is missing, run setup.bat or: .\\.venv\\Scripts\\python.exe download_model.py"
        )
    print(f"Model loaded in {time.time() - t_load:.1f}s", flush=True)

    if not batch:
        chunks = chunk_text(text, opts["max_chars"])
        printer = ProgressPrinter()
        t0 = time.time()
        try:
            info = synthesize(
                model,
                chunks,
                voice_wav=voice["wav"],
                out_path=target,
                transcript=voice["transcript"],
                control=opts["control"],
                cfg_value=opts["cfg"],
                inference_timesteps=opts["steps"],
                seed=opts["seed"],
                pause=opts["pause"],
                speed=opts["speed"],
                progress=printer,
            )
        finally:
            printer.close()
        print(
            f"Done — {info['duration']:.2f}s audio in {info['elapsed']:.1f}s  "
            f"({MODE_LABELS[info['mode']]}, {info['chunks']} chunk(s), voice: {voice['display']})"
        )
        print(f"  {target}")
        return 0

    # ---- batch -------------------------------------------------------------
    n = len(planned)
    mode = synthesis_mode(voice["transcript"], opts["control"])
    keep = {c["file"] for c in planned}
    if args.overwrite:
        for old in stale_manifest_files(folder, keep):
            old.unlink(missing_ok=True)

    folder.mkdir(parents=True, exist_ok=True)
    t_all = time.time()
    results: list[dict] = []
    for c in planned:
        chunks = chunk_text(c["text"], opts["max_chars"])
        printer = ProgressPrinter(prefix=f"[{c['index']}/{n}] ")
        try:
            info = synthesize(
                model,
                chunks,
                voice_wav=voice["wav"],
                out_path=c["path"],
                transcript=voice["transcript"],
                control=opts["control"],
                cfg_value=opts["cfg"],
                inference_timesteps=opts["steps"],
                seed=opts["seed"],
                pause=opts["pause"],
                speed=opts["speed"],
                progress=printer,
            )
        except Exception as e:  # noqa: BLE001
            raise SystemExit(
                f"\nClip {c['index']}/{n} ({c['path'].name}) failed: {e}\n"
                f"Already generated {len(results)} of {n} clips in {folder}"
            )
        finally:
            printer.close()
        results.append(
            {
                "index": c["index"],
                "file": c["file"],
                "label": c.get("label"),
                "text": c["text"],
                "duration": info["duration"],
                "chunks": info["chunks"],
                "elapsed": info["elapsed"],
                "mode": info["mode"],
            }
        )
        print(f"  {c['index']:0{max(2, len(str(n)))}d}/{n}  {c['file']:<28} {info['duration']:6.2f}s  ({info['elapsed']:.1f}s)")

    total_dur = round(sum(r["duration"] for r in results), 2)
    elapsed_all = round(time.time() - t_all, 1)
    manifest = {
        "version": 1,
        "project": folder.name,
        "source_script": script_path.name,
        "voice": voice["display"],
        "created": datetime.now().isoformat(timespec="seconds"),
        "mode": mode,
        "options": {
            "speed": opts["speed"],
            "pause": opts["pause"],
            "control": opts["control"],
            "preset": opts["preset"],
            "cfg_value": opts["cfg"],
            "inference_timesteps": opts["steps"],
            "seed": opts["seed"],
            "max_chars": opts["max_chars"],
        },
        "total_duration": total_dur,
        "clips": results,
    }
    (folder / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"\nDone — {n} clip(s), {total_dur:.2f}s audio in {elapsed_all:.1f}s  "
        f"({MODE_LABELS[mode]}, voice: {voice['display']})"
    )
    print(f"Folder:   {folder}")
    print(f"Manifest: {folder / MANIFEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
