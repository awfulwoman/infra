# code: language=python
"""OpenAI-compatible TTS proxy in front of Ollama's Phonon TTS.

Deployment: roles/system-tts-phonon-adapter (awfulwoman/infra), Docker on
apple-macmini-m4-16gb-malcolm (Colima), listening on the LAN address only.

Contract (roles/system-tts-phonon-adapter/README.md):
  POST /v1/audio/speech  OpenAI dialect in, Ollama Phonon out. Model and
                         voice names are mapped, WAV is always requested
                         from Ollama, then transcoded locally with ffmpeg
                         to the requested response_format.
  GET  /v1/models        Logical model names served by this proxy.
  GET  /health           200 + Ollama reachability (probe of /api/tags).

Mapping/transcoding logic lives in translation.py, which is stdlib-only
so CI (bare pytest) can unit test it; this module needs fastapi/httpx and
only ever runs in the Docker image.
"""
from __future__ import annotations

import asyncio
import logging
import os

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response

import translation as t


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


OLLAMA_BASE_URL = os.environ.get("TTS_OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_TIMEOUT = _env_float("TTS_OLLAMA_TIMEOUT", 10.0)
# Extra attempts on transient Ollama failures (connection errors, 5xx);
# 4xx answers are deterministic and are never retried.
OLLAMA_RETRIES = _env_int("TTS_RETRIES", 1)
FFMPEG_TIMEOUT = _env_float("TTS_FFMPEG_TIMEOUT", 5.0)
HEALTH_TIMEOUT = _env_float("TTS_HEALTH_TIMEOUT", 2.0)
STRIP_EMOJIS = _env_bool("TTS_STRIP_EMOJIS", True)

# No input text is ever logged; synthesis input stays in process memory.
log = logging.getLogger("tts_phonon_adapter")

app = FastAPI(title="tts-phonon-adapter", docs_url=None, redoc_url=None, openapi_url=None)


def _error(status: int, message: str, etype: str) -> JSONResponse:
    """OpenAI-style error body."""
    return JSONResponse(
        status_code=status,
        content={"error": {"message": message, "type": etype}},
    )


async def fetch_wav(ollama_model: str, text: str) -> tuple[bytes | None, JSONResponse | None]:
    """Request WAV from Ollama with one retry on transient failures."""
    payload = {
        "model": ollama_model,
        "input": text,
        "voice": t.OLLAMA_VOICE,
        "response_format": "wav",
    }
    url = f"{OLLAMA_BASE_URL}/v1/audio/speech"
    attempts = 1 + max(0, OLLAMA_RETRIES)
    for attempt in range(1, attempts + 1):
        try:
            async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT) as client:
                resp = await client.post(url, json=payload)
        except httpx.HTTPError as exc:
            log.warning("ollama call attempt %d/%d failed: %s", attempt, attempts, exc)
            last = f"{type(exc).__name__}: {exc}"
        else:
            if resp.status_code == 200 and resp.content:
                return resp.content, None
            # 4xx is deterministic (bad model, bad payload): retrying only
            # delays the inevitable upstream answer.
            if 400 <= resp.status_code < 500:
                return None, _error(
                    502,
                    f"Ollama rejected the TTS request (HTTP {resp.status_code}): "
                    f"{resp.text[:200]}",
                    "upstream_error",
                )
            last = f"HTTP {resp.status_code}: {resp.text[:200]}"
            log.warning("ollama call attempt %d/%d: %s", attempt, attempts, last)
        if attempt < attempts:
            await asyncio.sleep(0.2)
    return None, _error(
        502,
        f"Ollama TTS call failed after {attempts} attempt(s): {last}",
        "upstream_error",
    )


async def transcode(wav: bytes, ffmpeg_args: list[str]) -> tuple[bytes | None, str | None]:
    """Run ffmpeg on in-memory audio. Timeout and failure are surfaced, not swallowed."""
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-i", "pipe:0", *ffmpeg_args, "pipe:1",
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(wav), timeout=FFMPEG_TIMEOUT)
    except (asyncio.TimeoutError, TimeoutError):
        proc.kill()  # type: ignore[possibly-undefined]
        await proc.wait()
        return None, f"ffmpeg timeout after {FFMPEG_TIMEOUT}s"
    except FileNotFoundError:
        return None, "ffmpeg binary not found (container is built with ffmpeg)"
    if proc.returncode != 0:
        detail = (err or b"").decode(errors="replace").strip()[:300]
        return None, detail or f"ffmpeg exited {proc.returncode}"
    if not out:
        return None, "ffmpeg produced no output"
    return out, None


@app.post("/v1/audio/speech")
async def speech(body: dict):
    """OpenAI dialect in, Phonon audio out."""
    if not isinstance(body, dict):
        return _error(400, "request body must be a JSON object", "invalid_request_error")

    requested_model = body.get("model") or ""
    requested_voice = body.get("voice") or ""
    text = body.get("input")
    if not isinstance(text, str) or not text.strip():
        return _error(400, "'input' must be a non-empty string", "invalid_request_error")

    try:
        fmt_key, fmt = t.resolve_format(body.get("response_format"))
    except t.FormatError as exc:
        return _error(400, str(exc), "invalid_request_error")

    model = t.resolve_model(requested_model)
    voice = t.resolve_voice(requested_voice)

    cleaned = text
    if STRIP_EMOJIS:
        cleaned = t.strip_emojis(cleaned)
    cleaned = t.strip_markdown_emphasis(cleaned).strip()
    if not cleaned:
        return _error(400, "'input' contains no synthesizable text", "invalid_request_error")

    # Metadata only: the synthesis input itself is never logged.
    log.info(
        "speech: model=%r -> %s, voice=%r -> %s, format=%s, input %d chars",
        requested_model, model, requested_voice, voice, fmt_key, len(cleaned),
    )

    wav, err = await fetch_wav(model, cleaned)
    if err is not None:
        return err

    headers = {"x-tts-ollama-model": model}
    if fmt_key == "wav":
        return Response(content=wav, media_type=fmt["mime"], headers=headers)
    if fmt_key == "pcm":
        try:
            payload = t.wav_payload(wav)
        except ValueError as exc:
            return _error(502, f"Ollama returned unexpected audio: {exc}", "upstream_error")
        return Response(content=payload, media_type=fmt["mime"], headers=headers)

    out, transcode_err = await transcode(wav, list(fmt["ffmpeg"]))
    if transcode_err is not None:
        return _error(502, f"ffmpeg transcode failed: {transcode_err}", "upstream_error")
    return Response(content=out, media_type=fmt["mime"], headers=headers)


@app.get("/v1/models")
async def models():
    """OpenAI-ish model listing of the logical names this proxy serves."""
    return {
        "object": "list",
        "data": [
            {"id": name, "object": "model", "created": 0, "owned_by": "tts-phonon-adapter"}
            for name in sorted(t.MODEL_MAP)
        ],
    }


@app.get("/health")
async def health():
    """Always 200; Ollama reachability is reported in the body.

    Probes Ollama's models endpoint so a dead/furiously-spinning Ollama
    is visible to monitoring without the proxy failing liveness itself.
    """
    reachable = False
    detail: str | None = None
    try:
        async with httpx.AsyncClient(timeout=HEALTH_TIMEOUT) as client:
            resp = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
        reachable = resp.status_code == 200
        if not reachable:
            detail = f"HTTP {resp.status_code}"
    except Exception as exc:  # noqa: BLE001 - health must never raise
        detail = f"{type(exc).__name__}: {exc}"
    return {
        "status": "ok",
        "ollama": {"reachable": reachable, "base_url": OLLAMA_BASE_URL, "detail": detail},
        "models": dict(sorted(t.MODEL_MAP.items())),
    }
