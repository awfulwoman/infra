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

## Deploy

```bash
ansible-playbook playbooks/hosts/apple-macmini-m4-16gb-malcolm/core.yaml --tags system-speech-to-speech
```
