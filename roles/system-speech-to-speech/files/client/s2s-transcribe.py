#!/usr/bin/env python3
"""s2s-transcribe.py — batch transcription client for the malcolm speech-to-speech server.

Transcribes one audio file by streaming it over WebSocket to the local
HuggingFace speech-to-speech server (OpenAI Realtime dialect, v1.1.0) and
printing the final input-audio transcript to stdout. Designed to be wired
into Hermes as a command STT provider.

Protocol (speech-to-speech v1.1.0, src/speech_to_speech/api/openai_realtime):
  * client frame limit 256 KiB, server frame limit 4 MiB, 60 s idle close.
  * `session.update` deep-merges explicitly-set fields into the server's
    runtime config. NOTE the OpenAI GA schema requirements: the payload needs
    `session.type: "realtime"`, and nested models need their `type` set
    (`turn_detection.type: "server_vad"`); anything else is answered with
    `unknown_or_invalid_event`. Rejections are tolerated (stderr note): the
    transcript does not depend on the update.
  * Audio is streamed as base64 s16le PCM via `input_audio_buffer.append`.
    There is NO commit event in v1.1.0: server-side VAD segments the audio
    and STT runs per utterance.
  * Final transcript event: `conversation.item.input_audio_transcription.completed`
    (GA). The retired Conduit/relay-dialect finals `audio_transcript.done`
    (with `audio_transcript.delta` pieces) are also accepted.
  * `session.audio.input.turn_detection.create_response: false` stops the STT
    utterance from scheduling LLM generation + TTS audio. Turn detection itself
    must stay enabled, because VAD drives the STT path.
  * Language: the live STT backend (Parakeet TDT) auto-detects the input
    language and does not accept a language hint, so a concrete `--language`
    is sent as a request, but its rejection by the server is non-fatal.
  * The server has no authentication and binds the LAN only: never forward
    the port, and never run the server on 0.0.0.0.

stdout carries only the transcript; all diagnostics go to stderr. Exit 0 on
success, non-zero on any failure.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile
from typing import Any

try:
    import websockets
    from websockets.exceptions import (
        ConnectionClosed,
        InvalidHandshake,
        InvalidMessage,
        InvalidURI,
    )
except ImportError as exc:  # pragma: no cover - environment issue
    print(f"s2s-transcribe: missing dependency 'websockets': {exc}", file=sys.stderr)
    raise SystemExit(1)


SCRIPT = "s2s-transcribe"

# The gateway container does not resolve the bare hostname malcolm (Docker's
# embedded DNS knows no LAN records), so the default is its fixed LAN address.
DEFAULT_SERVER = "ws://192.168.1.99:8765/v1/realtime"
ENV_SERVER = "S2S_STT_WS_URL"

TARGET_RATE = 16000  # Hz
TARGET_CHANNELS = 1  # mono
BYTES_PER_SAMPLE = 2  # s16le

# GA (OpenAI Realtime) transcript events.
EVENT_INPUT_TRANSCRIPT_FINAL_GA = "conversation.item.input_audio_transcription.completed"
EVENT_INPUT_TRANSCRIPT_DELTA_GA = "conversation.item.input_audio_transcription.delta"
# Retired Conduit/relay-dialect transcript events (accepted for compatibility).
EVENT_INPUT_TRANSCRIPT_DELTA_BETA = "audio_transcript.delta"
EVENT_INPUT_TRANSCRIPT_FINAL_BETA = "audio_transcript.done"


def log(msg: str, *, verbose: bool = False, v: bool = False) -> None:
    """Diagnostics go to stderr. `v=True` lines only appear with --verbose."""
    if v and not verbose:
        return
    print(f"[{SCRIPT}] {msg}", file=sys.stderr)


class TranscribeError(Exception):
    """Fatal, user-facing failure. No retry will help (ffmpeg, config, empty transcript)."""


class TransportError(Exception):
    """Connect/handshake/protocol failure. Worth exactly one reconnect attempt."""


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog=SCRIPT,
        description="Transcribe one audio file via the malcolm speech-to-speech server.",
    )
    parser.add_argument(
        "--input",
        required=True,
        metavar="PATH",
        help="Path to the recording (any ffmpeg-decodable container, e.g. WebM/Opus).",
    )
    parser.add_argument(
        "--language",
        default="",
        metavar="LANG",
        help='ISO code of the input language (e.g. "en", "de"). Empty, omitted or '
        '"auto" lets the server auto-detect.',
    )
    parser.add_argument(
        "--server",
        default=None,
        metavar="URL",
        help=f"WebSocket URL of the speech-to-speech server (default: {DEFAULT_SERVER}; "
        f"overridable via env {ENV_SERVER}).",
    )
    parser.add_argument(
        "--ffmpeg",
        default="ffmpeg",
        metavar="BIN",
        help="ffmpeg binary to use for decoding (default: ffmpeg on PATH).",
    )
    parser.add_argument(
        "--idle-timeout",
        type=float,
        default=60.0,
        metavar="SECONDS",
        help="Abort if the server sends nothing for this long (default: 60, aligned "
        "with the server's 60 s idle close).",
    )
    parser.add_argument(
        "--chunk-ms",
        type=int,
        default=1000,
        metavar="MS",
        help="Approximate audio chunk length in milliseconds (default: 1000).",
    )
    parser.add_argument(
        "--grace",
        type=float,
        default=3.0,
        metavar="SECONDS",
        help="After the first final transcript event, keep listening this long for "
        "more utterances from the same clip (default: 3.0).",
    )
    parser.add_argument("--verbose", action="store_true", help="Log protocol events to stderr.")
    return parser.parse_args(argv)


def resolve_server(explicit: str | None) -> str:
    url = (explicit or os.environ.get(ENV_SERVER) or DEFAULT_SERVER).strip()
    if not url:
        raise TranscribeError(f"no server URL configured (pass --server or set {ENV_SERVER})")
    if not url.startswith(("ws://", "wss://")):
        raise TranscribeError(f"server URL must start with ws:// or wss://, got: {url!r}")
    return url


def decode_to_pcm(input_path: str, ffmpeg_bin: str) -> tuple[str, int]:
    """Decode any input container to s16le/16 kHz/mono PCM via ffmpeg.

    Returns (path, byte_count); the file lives in a directory the caller must
    keep alive for the duration of the run.
    """
    if not os.path.isfile(input_path):
        raise TranscribeError(f"input file not found: {input_path!r}")
    out_dir = tempfile.mkdtemp(prefix="s2s-transcribe-")
    out_path = os.path.join(out_dir, "decoded.pcm")
    cmd = [
        ffmpeg_bin, "-nostdin", "-loglevel", "error",
        "-i", input_path, "-vn",
        "-ac", str(TARGET_CHANNELS), "-ar", str(TARGET_RATE),
        "-acodec", "pcm_s16le", "-f", "s16le", out_path,
    ]
    try:
        proc = subprocess.run(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=120
        )
    except FileNotFoundError:
        raise TranscribeError(f"ffmpeg binary not found: {ffmpeg_bin!r}") from None
    except subprocess.TimeoutExpired as exc:
        raise TranscribeError(
            f"ffmpeg timed out after {exc.timeout:.0f}s on {input_path!r}"
        ) from exc
    if proc.returncode != 0:
        detail = (proc.stderr or "").strip()
        raise TranscribeError(
            f"ffmpeg failed (exit {proc.returncode}) on {input_path!r}: {detail or 'no stderr'}"
        )
    pcm_bytes = os.path.getsize(out_path)
    if pcm_bytes == 0:
        raise TranscribeError(f"ffmpeg produced 0 bytes of PCM from {input_path!r}")
    duration = pcm_bytes / (TARGET_RATE * TARGET_CHANNELS * BYTES_PER_SAMPLE)
    log(f"decoded {input_path!r} -> {pcm_bytes} B s16le/16 kHz/mono ({duration:.1f} s)")
    return out_path, pcm_bytes


def _transcript_text(event: dict[str, Any]) -> str:
    for key in ("transcript", "text"):
        value = event.get(key)
        if isinstance(value, str):
            return value
    return ""


async def stream_audio(ws: Any, pcm_path: str, bytes_per_chunk: int) -> None:
    """Send the entire recording as base64 `input_audio_buffer.append` events."""
    with open(pcm_path, "rb") as fh:
        while True:
            audio = fh.read(bytes_per_chunk)
            if not audio:
                break
            event = {
                "type": "input_audio_buffer.append",
                "audio": base64.b64encode(audio).decode("ascii"),
            }
            await ws.send(json.dumps(event))
            await asyncio.sleep(0.02)  # be a polite peer; do not burst-spam the LAN


async def run_once(server: str, pcm_path: str, args: argparse.Namespace) -> str:
    """One connection attempt. Returns the transcript; raises on failure."""
    bytes_per_chunk = max(
        BYTES_PER_SAMPLE, int(round(TARGET_RATE * TARGET_CHANNELS * BYTES_PER_SAMPLE * args.chunk_ms / 1000.0))
    )
    idle = max(1.0, args.idle_timeout)
    finals: list[str] = []
    deltas: list[str] = []
    saw_response_events = False
    update_rejections_left = 0
    language_hint = (args.language or "").strip()
    if language_hint.lower() in ("auto", "und"):
        language_hint = ""

    async with websockets.connect(server, max_size=4 * 1024 * 1024, close_timeout=5) as ws:
        log(f"connected to {server}")
        # 1. The server sends session.created on connect.
        first = await _recv_event(ws, idle)
        if first is None or first.get("type") != "session.created":
            raise TransportError(f"expected 'session.created', got {_type_of(first)}")
        # 2. Configure the session as a transcription-only consumer.
        #    GA schema quirks (verified against the live server): the payload
        #    needs `session.type: "realtime"` and the nested turn-detection
        #    model needs `type: "server_vad"` — without them the server
        #    answers unknown_or_invalid_event. Turn detection must stay ON
        #    (VAD drives the STT path); create_response=false stops the LLM/
        #    TTS stage from being scheduled on the transcribed utterance.
        #    Suppression and the language hint are sent as two separate
        #    updates, so a rejected language hint cannot discard suppression.
        #    A Parakeet backend rejects any concrete language code (it
        #    auto-detects); that rejection is tolerated (logged below).
        await ws.send(json.dumps({
            "type": "session.update",
            "session": {
                "type": "realtime",
                "audio": {
                    "input": {"turn_detection": {"type": "server_vad", "create_response": False}},
                },
            },
        }))
        update_rejections_left = 1
        if language_hint:
            await ws.send(json.dumps({
                "type": "session.update",
                "session": {
                    "type": "realtime",
                    "audio": {"input": {"transcription": {"language": language_hint}}},
                },
            }))
            update_rejections_left += 1
        else:
            log("no transcription language sent; server will auto-detect")
        # 3. Stream the audio in the background while consuming events.
        sender = asyncio.ensure_future(stream_audio(ws, pcm_path, bytes_per_chunk))

        finish = False
        grace_deadline = 0.0
        loop = asyncio.get_running_loop()
        try:
            while True:
                if finish:
                    timeout = grace_deadline - loop.time()
                    if timeout <= 0:
                        break
                else:
                    timeout = idle
                try:
                    message = await asyncio.wait_for(ws.recv(), timeout=timeout)
                except asyncio.TimeoutError:
                    if finish:
                        break  # grace window expired with no further events
                    raise TransportError(
                        f"server sent nothing for {args.idle_timeout:.0f} s; aborting"
                    ) from None
                if not isinstance(message, str):
                    raise TransportError(f"unexpected binary frame ({len(message)} B)")
                try:
                    event = json.loads(message)
                except ValueError as exc:
                    log(f"ignoring malformed frame: {str(message)[:120]!r} ({exc})", v=True)
                    continue
                etype = str(event.get("type", ""))
                log(f"event {etype}", v=True)

                if etype == "session.updated":
                    log("session config applied (create_response=false)")
                elif etype == "error":
                    if update_rejections_left > 0:
                        update_rejections_left -= 1
                        log(
                            "note: server rejected a session.update "
                            f"({str(event)[:180]}); continuing without it"
                        )
                        if language_hint and "not supported by the active STT backend" in str(event):
                            log(
                                "note: requested language "
                                f"{language_hint!r} was not applied; the Parakeet "
                                "STT backend auto-detects the language anyway "
                                "(pass no --language to silence this)"
                            )
                        continue
                    raise TransportError(f"server error event: {json.dumps(event)[:220]}")
                elif etype in (EVENT_INPUT_TRANSCRIPT_FINAL_GA, EVENT_INPUT_TRANSCRIPT_FINAL_BETA):
                    text = _transcript_text(event)
                    if not text and deltas:
                        text = "".join(deltas)
                    finals.append(text)
                    deltas = []
                    log(f"final transcript #{len(finals)}: {text[:200]!r}")
                    if not finish:
                        finish = True
                        grace_deadline = loop.time() + max(0.0, args.grace)
                elif etype in (EVENT_INPUT_TRANSCRIPT_DELTA_GA, EVENT_INPUT_TRANSCRIPT_DELTA_BETA):
                    piece = _transcript_text(event)
                    if piece:
                        deltas.append(piece)
                elif etype == "error":
                    raise TransportError(f"server error event: {json.dumps(event)[:220]}")
                elif etype.startswith("response.") and not saw_response_events:
                    saw_response_events = True
                    log(f"note: server emitted {etype} despite create_response=false (LLM/TTS ran)")
                # everything else (speech_started/stopped, session.updated, ...) is noise here
            # Loop done: make sure the sender finished flushing all chunks.
            await _flush_sender(sender, ws)
        except TransportError:
            sender.cancel()
            raise
        except ConnectionClosed as exc:
            sender.cancel()
            if finish and finals:
                log("connection closed during grace window; finalizing collected transcript")
                return finalize(finals)
            raise TransportError(f"connection closed by server: {exc}") from exc
        except BaseException:
            sender.cancel()
            raise
        return finalize(finals)


def _type_of(event: dict[str, Any] | None) -> str:
    return str((event or {}).get("type", "<nothing>"))


async def _flush_sender(sender: "asyncio.Future[None]", ws: Any) -> None:
    """Wait (briefly) until all audio has been appended, then tear down."""
    if sender.done():
        sender.result()  # re-raise a sender failure if there was one
        return
    try:
        await asyncio.wait_for(asyncio.shield(sender), timeout=10)
        sender.result()
    except asyncio.TimeoutError:
        sender.cancel()
        log("note: stopped waiting for audio flush after 10 s")


async def _recv_event(ws: Any, timeout: float) -> dict[str, Any] | None:
    try:
        message = await asyncio.wait_for(ws.recv(), timeout=timeout)
    except asyncio.TimeoutError:
        return None
    if not isinstance(message, str):
        raise TransportError("first server frame was not a text frame")
    try:
        return json.loads(message)
    except ValueError as exc:
        raise TransportError(f"first server frame was not valid JSON: {exc}") from exc


def finalize(finals: list[str]) -> str:
    transcript = "\n".join(part.strip() for part in finals if part.strip()).strip()
    if not transcript:
        raise TranscribeError(
            f"server returned an empty transcript ({len(finals)} final transcript event(s), no text)"
        )
    return transcript


async def transcribe(server: str, pcm_path: str, args: argparse.Namespace) -> str:
    """Full run with at most one reconnect attempt on transport failures."""
    attempts = 2
    last_transport: TransportError | None = None
    for attempt in range(1, attempts + 1):
        log(f"attempt {attempt}/{attempts}: connecting to {server}")
        try:
            return await run_once(server, pcm_path, args)
        except (TransportError, ConnectionClosed, InvalidHandshake, InvalidMessage, InvalidURI, OSError) as exc:
            last_transport = TransportError(str(exc) or exc.__class__.__name__)
            if attempt < attempts:
                log(f"transport failure: {last_transport}; retrying once")
                await asyncio.sleep(1.0)
    raise TransportError(f"{last_transport} (after {attempts} attempt(s))")


def main() -> int:
    args = parse_args()
    try:
        server = resolve_server(args.server)
        pcm_path, _ = decode_to_pcm(args.input, args.ffmpeg)
        try:
            transcript = asyncio.run(transcribe(server, pcm_path, args))
        finally:
            # Best-effort cleanup of the decode directory.
            decode_dir = os.path.dirname(pcm_path)
            try:
                import shutil

                shutil.rmtree(decode_dir, ignore_errors=True)
            except Exception:  # noqa: BLE001
                pass
    except (TranscribeError, TransportError) as exc:
        log(f"error: {exc}")
        return 1
    print(transcript)
    return 0


if __name__ == "__main__":
    sys.exit(main())
