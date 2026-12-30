"""Download the VoxCPM2 weights into models\\VoxCPM2.

Usage:
    python download_model.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEST = ROOT / "models" / "VoxCPM2"
REPO = "openbmb/VoxCPM2"


def main() -> int:
    from huggingface_hub import snapshot_download

    DEST.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {REPO} -> {DEST}", flush=True)
    snapshot_download(repo_id=REPO, local_dir=str(DEST))
    total = sum(p.stat().st_size for p in DEST.rglob("*") if p.is_file())
    print(f"Done. {total / 1e9:.2f} GB in {DEST}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
