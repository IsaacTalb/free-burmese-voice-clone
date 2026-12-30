# -*- coding: utf-8 -*-
"""Small text helpers shared by the server and the CLI."""
from __future__ import annotations

import re


def build_control_text(control: str, text: str) -> str:
    """Prefix ``text`` with a VoxCPM2 control instruction, e.g. ``(happy tone)…``."""
    control = (control or "").strip().strip("()").strip()
    return f"({control}){text}" if control else text


def chunk_text(text: str, max_chars: int = 90) -> list[str]:
    """Split text into short chunks for stable synthesis.

    Splits on sentence terminators (Burmese '။', '.', '!', '?') and newlines,
    then greedily packs segments up to ``max_chars`` characters.
    """
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        return []

    parts = re.split(r"(?<=[။.!?])|\n+", text)
    segments = [p.strip() for p in parts if p and p.strip()]

    chunks: list[str] = []
    cur = ""

    def flush() -> None:
        nonlocal cur
        if cur:
            chunks.append(cur)
            cur = ""

    for seg in segments:
        if len(seg) > max_chars:
            flush()
            piece = ""
            for word in seg.split():
                cand = (piece + " " + word).strip()
                if len(cand) <= max_chars:
                    piece = cand
                else:
                    if piece:
                        chunks.append(piece)
                    while len(word) > max_chars:
                        chunks.append(word[:max_chars])
                        word = word[max_chars:]
                    piece = word
            if piece:
                chunks.append(piece)
            continue

        cand = (cur + " " + seg).strip() if cur else seg
        if len(cand) <= max_chars:
            cur = cand
        else:
            flush()
            cur = seg

    flush()
    return chunks
