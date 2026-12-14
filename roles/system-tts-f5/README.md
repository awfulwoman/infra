# system-tts-f5

Installs an [F5-TTS](https://github.com/SWivid/F5-TTS) text-to-speech server
that speaks the [Wyoming protocol](https://github.com/OHF-Voice/wyoming), with
zero-shot voice cloning from a single reference clip. Same pattern as the
sibling TTS roles (`system-tts-chatterbox`, `system-tts-kokoro`,
`system-tts-pocket-tts`): uv-managed Python 3.11 venv plus a per-user launchd
LaunchAgent, macOS only.

**Not currently deployed.** The role was removed from malcolm's playbook in
July 2026 (commit `61904e57`): its model held unified memory while idle
alongside Chatterbox. It is kept implemented and ready for a host that can
spare the memory; no playbook includes it today.

## What it does

- Installs `uv` via Homebrew and creates a dedicated Python 3.11 venv with
  `f5-tts`, `wyoming`, and `numpy`.
- Deploys `server.py`, a Wyoming TTS server that wraps the F5-TTS API
  (`F5TTS.infer`) and streams 24 kHz 16-bit PCM audio.
- Deploys the single reference clip `files/voice.m4a` to
  `{{ system_f5_base_dir }}/voice.m4a`. At startup the server converts it with
  `ffmpeg` to 24 kHz mono WAV and trims it to 15 seconds (F5-TTS works best
  with 5–15 s reference clips).
- Deploys and loads the LaunchAgent `com.awfulwoman.f5-tts`
  (`RunAtLoad`/`KeepAlive`), reloading on script or plist changes. The
  environment sets `HF_TOKEN` for model downloads and
  `PYTORCH_ENABLE_MPS_FALLBACK=1` so MPS works on Apple Silicon.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `system_f5_base_dir` | `{{ awfulwoman_opt_dir }}/f5-tts` | Install directory (script, venv, voices, logs) |
| `system_f5_host` / `system_f5_port` | `0.0.0.0` / `10202` | Bind address of the Wyoming server |
| `system_f5_speed` | `1.0` | Speech rate multiplier (`0.5`–`2.0`) |
| `system_f5_hf_token` | 1Password `External - HuggingFace` › `token` | Hugging Face token for model downloads |

## Platforms

macOS only (launchd). `tasks/main.yaml` includes `install-macos.yaml` only
when `ansible_facts['os_family'] == 'Darwin'`.
