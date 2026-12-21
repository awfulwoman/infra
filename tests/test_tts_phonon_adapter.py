"""Unit tests for the TTS Phonon adapter's stdlib-only logic.

The proxy (roles/system-tts-phonon-adapter) serves the OpenAI
/v1/audio/speech dialect in front of Ollama Phonon on malcolm. CI runs
bare pytest, so these tests import only the pure module (translation.py)
via the pythonpath entry in pytest.ini; the fastapi/httpx service code
is exercised against real Ollama by the role's check.sh, not here.
"""
import struct

import pytest

from translation import (
    DEFAULT_FORMAT,
    DEFAULT_MODEL,
    FORMATS,
    MODEL_MAP,
    OLLAMA_VOICE,
    FormatError,
    resolve_format,
    resolve_model,
    resolve_voice,
    strip_emojis,
    strip_markdown_emphasis,
    wav_payload,
    wav_payload_offset,
)


# Model map / voice ---------------------------------------------------------

def test_model_map_is_single_entry():
    """English-only scope cut: one mapping, phonon -> phonon:latest."""
    assert MODEL_MAP == {"phonon": "phonon:latest"}


@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        ("phonon", "phonon:latest"),
        ("Phonon", "phonon:latest"),
        ("  phonon  ", "phonon:latest"),
        # OpenAI clients and gateway leftovers collapse to the single entry.
        ("default", "phonon:latest"),
        ("tts-1", "phonon:latest"),
        ("gpt-4o-mini-tts", "phonon:latest"),
        ("", "phonon:latest"),
        (" ", "phonon:latest"),
        (None, "phonon:latest"),
    ],
)
def test_unknown_models_collapse_to_default(requested, expected):
    assert resolve_model(requested) == expected
    assert DEFAULT_MODEL == "phonon:latest"


def test_voice_is_always_ollama_default():
    """Ollama 400s on OpenAI voice names; the proxy always sends 'default'."""
    for requested in ("alloy", "shimmer", "Annika", "", None):
        assert resolve_voice(requested) == OLLAMA_VOICE
        assert OLLAMA_VOICE == "default"


# Format table --------------------------------------------------------------

def test_format_table_matches_service_contract():
    """Every contract format, with exact MIME and the ffmpeg tail args."""
    assert FORMATS["wav"]["mime"] == "audio/wav"
    assert FORMATS["wav"]["ffmpeg"] == []
    assert FORMATS["pcm"]["mime"] == "application/octet-stream"
    assert FORMATS["pcm"]["ffmpeg"] == []
    assert FORMATS["opus"]["mime"] == "audio/opus"
    assert list(FORMATS["opus"]["ffmpeg"]) == ["-c:a", "libopus", "-b:a", "64k", "-f", "ogg"]
    assert FORMATS["mp3"]["mime"] == "audio/mpeg"
    assert list(FORMATS["mp3"]["ffmpeg"]) == ["-f", "mp3", "-b:a", "64k"]
    assert FORMATS["aac"]["mime"] == "audio/aac"
    assert list(FORMATS["aac"]["ffmpeg"]) == ["-c:a", "aac", "-b:a", "64k", "-f", "adts"]
    assert FORMATS["flac"]["mime"] == "audio/flac"
    assert list(FORMATS["flac"]["ffmpeg"]) == ["-f", "flac"]


def test_format_default_is_openai_mp3():
    key, _ = resolve_format(None)
    assert key == "mp3" == DEFAULT_FORMAT
    key, _ = resolve_format("")
    assert key == "mp3"


def test_format_lookup_is_case_insensitive():
    key, _ = resolve_format("Opus")
    assert key == "opus"
    key, _ = resolve_format(" WAV ")
    assert key == "wav"


def test_unknown_format_raises():
    with pytest.raises(FormatError) as excinfo:
        resolve_format("wma")
    # The error must tell the caller what is supported.
    assert "wma" in str(excinfo.value)
    assert "flac" in str(excinfo.value)


# Emoji and emphasis stripping ----------------------------------------------

def test_strip_emojis_removes_pictographs():
    assert strip_emojis("Hello 🚀 fire 🔥 world 🏳️‍🌈 end") == "Hello  fire  world  end"


def test_strip_emojis_keeps_prose():
    assert strip_emojis("Grüße, hello, 2 + 2 = 4.") == "Grüße, hello, 2 + 2 = 4."


def test_strip_markdown_emphasis():
    assert strip_markdown_emphasis("**bold** *italic* _under_ `code`") == "bold italic under code"
    assert strip_markdown_emphasis("plain text stays the same") == "plain text stays the same"


# WAV parsing ---------------------------------------------------------------

def _canonical_wav(pcm: bytes) -> bytes:
    """44-byte canonical pcm_s16le WAV with the given payload."""
    header = (
        b"RIFF"
        + struct.pack("<I", 36 + len(pcm))
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, 24000, 48000, 2, 16)
        + b"data"
        + struct.pack("<I", len(pcm))
    )
    assert len(header) == 44
    return header + pcm


def test_wav_payload_offset_canonical():
    pcm = b"\x00\x01" * 100
    assert wav_payload_offset(_canonical_wav(pcm)) == 44


def test_wav_payload_roundtrip():
    pcm = bytes(range(256))
    assert wav_payload(_canonical_wav(pcm)) == pcm


def test_wav_payload_with_list_chunk_before_data():
    pcm = b"payload"
    header44 = _canonical_wav(pcm)
    chunk = b"LIST" + struct.pack("<I", 2) + b"ab"
    wav = header44[:36] + chunk + header44[36:]
    off = wav_payload_offset(wav)
    assert off == 44 + len(chunk)
    assert wav[off:] == pcm


def test_wav_payload_rejects_non_wav():
    for bad in (b"", b"RIFF", b"RIFF\x00\x00WAVE", b"MP3!MP3!datachunkpadding", b"NONSENSE"):
        with pytest.raises(ValueError):
            wav_payload_offset(bad)


def test_wav_payload_rejects_wave_without_data_chunk():
    wav = b"RIFF" + struct.pack("<I", 8) + b"WAVE" + b"CUE " + struct.pack("<I", 0)
    with pytest.raises(ValueError, match="no data chunk"):
        wav_payload_offset(wav)


def test_wav_payload_offset_survives_riff_size_field_lies():
    """Real-world upstream bugs: an incorrect RIFF size must not shift 'data'."""
    pcm = b"\x01\x02\x03\x04"
    wav = _canonical_wav(pcm)
    corrupted = wav[:4] + struct.pack("<I", 0xFFFFFFFF) + wav[8:]
    assert corrupted[:4] == b"RIFF" and corrupted[8:12] == b"WAVE"
    assert wav_payload_offset(corrupted) == wav_payload_offset(wav) == 44
