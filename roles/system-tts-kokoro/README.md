# system-tts-kokoro

Installs a [Kokoro-82M](https://github.com/hexgrad/kokoro)
text-to-speech server that speaks the [Wyoming protocol](https://github.com/OHF-Voice/wyoming).
Kokoro is a small, fast model with fixed preset voices — no cloning, no
reference clips. Same pattern as the sibling TTS roles
(`system-tts-chatterbox`, `system-tts-f5`, `system-tts-pocket-tts`):
uv-managed Python 3.11 venv plus a per-user launchd LaunchAgent, macOS only.

**Not currently deployed.** The role was removed from malcolm's playbook in
July 2026 (commit `61904e57`): its model held unified memory while idle
alongside Chatterbox. It is kept implemented and ready for a host that can
spare the memory; no playbook includes it today.

## What it does

- Installs `uv` via Homebrew and creates a dedicated Python 3.11 venv with
  `kokoro`, `wyoming`, and `numpy`.
- Deploys `server.py`, a Wyoming TTS server that wraps the Kokoro pipeline
  and streams 24 kHz 16-bit PCM audio.
- Deploys and loads the LaunchAgent `com.awfulwoman.kokoro`
  (`RunAtLoad`/`KeepAlive`), reloading on script or plist changes. The
  environment sets `HF_TOKEN` for model downloads.

## Voices

The server offers 10 preset voices from the Kokoro voice pack, selectable per
request and in the Wyoming `Describe` info:

- American English (female): `af_heart`, `af_bella`, `af_sarah`, `af_sky`
- American English (male): `am_adam`, `am_michael`
- British English (female): `bf_emma`, `bf_isabella`
- British English (male): `bm_george`, `bm_lewis`

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `system_kokoro_base_dir` | `{{ awfulwoman_opt_dir }}/kokoro` | Install directory (script, venv, logs) |
| `system_kokoro_host` / `system_kokoro_port` | `0.0.0.0` / `10201` | Bind address of the Wyoming server |
| `system_kokoro_voice` | `af_heart` | Default preset voice (see the list above) |
| `system_kokoro_speed` | `1.0` | Speech rate multiplier (`0.5`–`2.0`) |
| `system_kokoro_hf_token` | 1Password `External - HuggingFace` › `token` | Hugging Face token for model downloads |

## Platforms

macOS only (launchd). `tasks/main.yaml` includes `install-macos.yaml` only
when `ansible_facts['os_family'] == 'Darwin'`.
