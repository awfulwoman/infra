# code: language=python
"""Model, voice, format and WAV plumbing for the TTS Phonon adapter.

Kept stdlib-only on purpose: CI runs bare pytest (no fastapi installed)
and unit tests import this module directly via the pytest.ini pythonpath.
The fastapi/httpx shell lives in main.py and only ships inside the Docker
image built by roles/system-tts-phonon-adapter.
"""
from __future__ import annotations

import re

# Logical -> Ollama model map. TTS is English-only: exactly one entry.
# Additional Ollama models could be added to this map later (see README).
MODEL_MAP: dict[str, str] = {
    "phonon": "phonon:latest",
}
# Ollama collapses every 'unknown' model to this entry (verified: unknown
# models 404 on Ollama itself, the proxy absorbs that).
DEFAULT_MODEL = "phonon:latest"

# Ollama only understands its own voice naming: OpenAI voice names such as
# "alloy" are rejected with HTTP 400 (verified 2026-12-21). The proxy logs
# whatever the client requested and always synthesises with "default".
OLLAMA_VOICE = "default"

# Requested response format -> ffmpeg encoder args + response MIME type.
# "wav" is passed through untouched; "pcm" sheds its RIFF header and
# becomes the raw s16le 24 kHz payload; everything else is transcoded.
FORMATS: dict[str, dict[str, object]] = {
    "wav": {"ffmpeg": [], "mime": "audio/wav"},
    "pcm": {"ffmpeg": [], "mime": "application/octet-stream"},
    "opus": {"ffmpeg": ["-c:a", "libopus", "-b:a", "64k", "-f", "ogg"], "mime": "audio/opus"},
    "mp3": {"ffmpeg": ["-f", "mp3", "-b:a", "64k"], "mime": "audio/mpeg"},
    "aac": {"ffmpeg": ["-c:a", "aac", "-b:a", "64k", "-f", "adts"], "mime": "audio/aac"},
    "flac": {"ffmpeg": ["-f", "flac"], "mime": "audio/flac"},
}
# OpenAI's own default response_format is mp3.
DEFAULT_FORMAT = "mp3"


class FormatError(ValueError):
    """Raised for an unknown response_format value (maps to HTTP 400)."""


def resolve_model(name: str | None) -> str:
    """Map a client-supplied model name to an Ollama model.

    Anything unknown (OpenAI clients love to send "default", "tts-1" or
    whole model id strings) collapses to the single Phonon entry, so a
    client can never point the proxy at something Ollama must reject.
    """
    key = (name or "").strip().lower()
    return MODEL_MAP.get(key, DEFAULT_MODEL)


def resolve_voice(name: str | None) -> str:
    """Always "default"; the requested voice is logged upstream instead."""
    return OLLAMA_VOICE


def resolve_format(name: str | None) -> tuple[str, dict[str, object]]:
    """Case-insensitive response_format lookup.

    Returns (canonical_name, spec). Absent -> OpenAI's default (mp3).
    Unknown values raise FormatError, which main.py maps to a 400.
    """
    key = (name or DEFAULT_FORMAT).strip().lower()
    if key not in FORMATS:
        supported = ", ".join(sorted(FORMATS))
        raise FormatError(f"unsupported response_format '{name}' (supported: {supported})")
    return key, FORMATS[key]


# Emoji and symbol ranges a voice synthesis engine should never hear:
# pictographs/supplemental symbols, misc symbols & dingbats, regional
# indicators (flags), variation selectors and the zero-width joiner.
_EMOJI_RE = re.compile(
    "["
    "\U0001f000-\U0001faff"  # symbols and pictographs, incl. flags
    "\u2600-\u27bf"          # misc symbols, dingbats
    "\ufe0e-\ufe0f"          # variation selectors
    "\u200d"                 # zero-width joiner
    "]+"
)

# Flat removal of markdown emphasis/code markers. Deliberately trivial:
# not a markdown parser, just stripping the characters that Phonon reads
# out loud otherwise.
_EMPHASIS_RE = re.compile(r"[*_`]+")


def strip_emojis(text: str) -> str:
    """Remove emoji/symbol codepoints from synthesis input."""
    return _EMOJI_RE.sub("", text)


def strip_markdown_emphasis(text: str) -> str:
    """Strip markdown emphasis and code markers (asterisk, underscore, backtick)."""
    return _EMPHASIS_RE.sub("", text)


def wav_payload_offset(buf: bytes) -> int:
    """Byte offset of the PCM payload inside a RIFF/WAVE byte string.

    Ollama returns canonical pcm_s16le 24 kHz WAV, but this parses chunk
    headers properly so a LIST or fact chunk ahead of "data" cannot shift
    the payload slice (a hard-coded offset would corrupt such files).
    Raises ValueError when the input is not a RIFF WAVE with a data chunk.
    """
    if len(buf) < 12 or buf[0:4] != b"RIFF" or buf[8:12] != b"WAVE":
        raise ValueError("not a RIFF/WAVE file")
    pos = 12
    while pos + 8 <= len(buf):
        chunk_id = buf[pos : pos + 4]
        chunk_size = int.from_bytes(buf[pos + 4 : pos + 8], "little")
        pos += 8
        if chunk_id == b"data":
            return pos
        # Chunks are word aligned; tolerate odd padding sizes.
        pos += chunk_size + (chunk_size & 1)
    raise ValueError("no data chunk in WAVE file")


def wav_payload(buf: bytes) -> bytes:
    """Strip the RIFF header, returning raw s16le PCM bytes."""
    return buf[wav_payload_offset(buf) :]
