# system-speech-to-speech

Runs Hugging Face's
[speech-to-speech](https://github.com/huggingface/speech-to-speech) on
malcolm: local STT and TTS behind an OpenAI Realtime WebSocket.

It ran as the Conduit speech server for
[`composition-hermes-jarvis`](../composition-hermes-jarvis/README.md) until
infra#532 removed that plugin; the service is **kept installed, unused**, so
the next caller can point at it as is. Any caller names its own endpoint and
key for the LLM stage via the variables below (the role defaults keep it on
Ollama on this host).

It runs natively — a Homebrew `uv` venv (Python 3.12) at
`{{ system_speech_to_speech_base_dir }}` — and not in Docker, because the
STT stack uses MLX on Apple Silicon, which is not reachable from a
container. A per-user launchd LaunchAgent
(`com.awfulwoman.speech-to-speech`, `RunAtLoad` + `KeepAlive`) keeps it
running; logs land in `<base dir>/logs/`.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `system_speech_to_speech_version` | `1.1.0` | PyPI package version (Renovate-pinned) |
| `system_speech_to_speech_base_dir` | `{{ awfulwoman_opt_dir }}/speech-to-speech` | Venv and logs |
| `system_speech_to_speech_host` | `{{ host_ipv4 }}` | Bind address. The service has **no authentication**: bind the LAN address only, never `0.0.0.0`, and do not forward the port |
| `system_speech_to_speech_port` | `8765` | WebSocket port (malcolm's gatus monitors it) |
| `system_speech_to_speech_num_pipelines` | `2` | One pipeline per concurrent socket (sized for the Conduit client this used to serve) |
| `system_speech_to_speech_tts` | `phonon` | TTS engine |
| `system_speech_to_speech_phonon_model` | `gradium/phonon-31m-en` | Public Apache-2.0 checkpoint, not the gated 40M default. English only |
| `system_speech_to_speech_phonon_voice` | *(empty)* | Optional Phonon voice override |
| `system_speech_to_speech_llm_backend` | `chat-completions` | LLM stage backend |
| `system_speech_to_speech_llm_base_url` | `{{ llm_default_openai_uri }}` | LLM endpoint |
| `system_speech_to_speech_llm_model` | `{{ llm_default_model }}` | LLM model |
| `system_speech_to_speech_llm_api_key` | `ollama` | API key for the LLM endpoint |

## Decisions

- **No authentication.** The service binds the LAN address only and the
  port is not forwarded. The launchd plist is mode 0600 and deployed with
  `no_log`, because it embeds the LLM API key.
- **STT is the S2S default**: Parakeet TDT via MLX, 25 European languages
  including German. TTS is local Phonon.
- **The LLM stage defaults to Ollama on the same host**, and that is the live
  configuration on malcolm since the Conduit overrides were removed
  (infra#532).

## Client: `s2s-transcribe.py` (Hermes voice dictation)

`files/client/s2s-transcribe.py` is a batch transcription client for this
server's OpenAI Realtime WebSocket dialect, built for the Hermes gateway's
command-provider STT registry (`stt.providers.<name>: type: command`).
The gateway hands it the raw voice note (WebM/Opus, 48 kHz) via
`{input_path}`; the script decodes it with ffmpeg to s16le/16 kHz mono PCM,
streams ~1 s chunks (~43 KiB base64, under the 256 KiB client frame limit)
as `input_audio_buffer.append`, prints the final transcript to stdout and
exits non-zero on any failure (diagnostics go to stderr). Single file,
stdlib plus `websockets` only.

Dialect notes, verified against the live v1.1.0 server (2026-12-21):

- There is no `input_audio_buffer.commit` in this dialect: server-side VAD
  segments the audio and auto-commits, and the final transcript arrives as
  `conversation.item.input_audio_transcription.completed` (the retired
  Conduit relay's `audio_transcript.done` is still tolerated).
- `session.update` needs the OpenAI GA schema fields `session.type:
  "realtime"` and, nested inside it, `turn_detection.type: "server_vad"`.
  The client sends transcription-only scheduling (`create_response: false`)
  and the `{language}` hint as two separate updates, so one rejected field
  cannot discard the suppression. With suppression applied the utterance
  does not trigger the LLM/TTS stage.
- The Parakeet TDT STT backend auto-detects the input language and rejects
  any concrete language code ("Language 'en' is not supported by the
  active STT backend"); such a rejection is non-fatal for the client. The
  provider config below passes `language: auto`, which the script treats
  as "no hint": EN and DE clips both auto-detect.

Server URL: default `ws://192.168.1.99:8765/v1/realtime`, overridable via
the `S2S_STT_WS_URL` env var or `--server`. The default is pinned to
malcolm's fixed LAN address (`host_ipv4` = 192.168.1.99) because the s6
gateway container on agatha cannot resolve the single-label name
`malcolm`; the template below pins the same address explicitly.
The service has no authentication: it is reachable from the LAN only and
the port must stay unforwarded.

Config snippet for the gateway (`/opt/data/config.yaml`; applied by the
supervisor after review — this role ships only the client and its docs):

```yaml
stt:
  provider: malcolm-s2s
  providers:
    malcolm-s2s:
      type: command
      command: >-
        /opt/data/bin/s2s-transcribe.py
        --input {input_path}
        --language {language}
        --server ws://192.168.1.99:8765/v1/realtime
      language: auto    # {language} -> "auto": script omits the hint, Parakeet auto-detects
      output_format: txt
      timeout: 300
      normalize: false  # the script decodes the WebM/Opus recording itself
```

## Deploy

```bash
ansible-playbook playbooks/hosts/apple-macmini-m4-16gb-malcolm/core.yaml --tags system-speech-to-speech
```
