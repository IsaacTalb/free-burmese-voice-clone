"""Shared speech delivery presets for the local CLI and web API.

These are VoxCPM2 text control hints, not separate models or guarantees of
nonverbal sound synthesis. Natural leaves transcript-assisted cloning intact.
"""
from __future__ import annotations

CONTROL_MAX = 200

# id, group, display label, short control hint
_ROWS = [
    ("natural", "Narration & everyday", "Natural / Hi-Fi", ""),
    ("calm", "Narration & everyday", "Calm", "calm, soft and gentle conversational tone"),
    ("podcast", "Narration & everyday", "Podcast host", "relaxed intimate podcast host, conversational cadence, clear and engaging"),
    ("storyteller", "Narration & everyday", "Storyteller", "expressive warm storyteller, natural rhythms, varied emphasis and dramatic pauses"),
    ("documentary", "Narration & everyday", "Documentary", "measured documentary narration, thoughtful, clear, composed"),
    ("news", "Narration & everyday", "News anchor", "serious confident news-anchor delivery, articulate and professional"),
    ("explainer", "Narration & everyday", "Explainer", "friendly curious explainer, clear pronunciation, animated emphasis"),
    ("cinematic", "Narration & everyday", "Cinematic trailer", "deep dramatic cinematic narration, deliberate pauses, growing intensity"),
    ("happy", "Emotion", "Happy", "cheerful, warm and happy tone"),
    ("excited", "Emotion", "Excited", "excited, energetic, lively and enthusiastic"),
    ("sad", "Emotion", "Sad", "sad and emotional, soft sincere tone, speaking slowly"),
    ("heartbroken", "Emotion", "Heartbroken", "heartbroken, fragile and tearful, trembling voice, sincere restraint"),
    ("angry", "Emotion", "Angry", "angry, irritated, firm sharp emphasis, controlled intensity"),
    ("aggressive", "Emotion", "Aggressive", "forceful aggressive angry delivery, intense and emphatic, sharply articulated"),
    ("furious", "Emotion", "Furious", "furious, raised voice, explosive indignation and strong emotional emphasis"),
    ("fearful", "Emotion", "Scared", "fearful and anxious, trembling uncertain voice, tense breathing and pacing"),
    ("surprised", "Emotion", "Surprised", "genuinely surprised, sudden lively emphasis, incredulous tone"),
    ("suspense", "Character & comedy", "Suspense", "low quiet suspenseful storyteller, tense measured pacing, dramatic emphasis"),
    ("playful", "Character & comedy", "Playful", "cheeky playful amused storyteller, subtle comedic timing and expressive reactions"),
    ("sarcastic", "Character & comedy", "Sarcastic", "dry teasing sarcastic delivery, ironic emphasis and deadpan timing"),
    ("deadpan", "Character & comedy", "Deadpan", "deliberately flat deadpan comedy, understated timing, straight-faced delivery"),
    ("villain", "Character & comedy", "Villain", "ominous theatrical villain voice, controlled menace and dramatic pauses"),
    ("whisper", "Vocal delivery", "Whisper", "whispering softly, intimate breathy delivery"),
    ("shout", "Vocal delivery", "Shouting", "loud raised voice, urgent emphatic shouting, clear words"),
    ("laughing", "Vocal delivery", "Laughing tone", "amused chuckling tone, smiling voice, natural light laughter while speaking"),
    ("crying", "Vocal delivery", "Crying tone", "tearful emotional speech, softly sobbing and trembling, keep words intelligible"),
    ("breathless", "Vocal delivery", "Breathless", "breathless urgent speech, short quick breaths, animated yet intelligible"),
]

PRESETS = tuple({"id": key, "group": group, "label": label, "control": control}
                for key, group, label, control in _ROWS)
PRESET_IDS = tuple(row["id"] for row in PRESETS)
_BY_ID = {row["id"]: row for row in PRESETS}


def resolve_control(preset: str | None = None, custom: str = "") -> str:
    """Resolve a named style or custom hint, never both."""
    if preset is None or preset == "":
        return custom
    if not isinstance(preset, str) or preset not in _BY_ID:
        raise ValueError("Unknown voice preset. Choose a listed preset.")
    if custom.strip():
        raise ValueError("Choose either a voice preset or a custom emotion hint, not both.")
    return _BY_ID[preset]["control"]
