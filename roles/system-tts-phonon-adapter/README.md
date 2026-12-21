# system-tts-phonon-adapter

OpenAI-format TTS bridge in front of Ollama's Phonon TTS on malcolm, for
the Hermes gateway. The gateway speaks the OpenAI `/v1/audio/speech`
dialect (voices such as "alloy", formats such as mp3/opus). Ollama only
accepts `voice: "default"` and `wav`/`pcm` and rejects everything else
with HTTP 400 — the gateway's voice path was therefore dead-ended by the
upstream until this proxy. See `/opt/data/projects/speech-stack/voice-stack-status.md`
(2026-12-21 verified facts) for the investigation.

The proxy absorbs both discrepancies: it maps model and voice names,
always requests WAV from Ollama, and transcodes locally with ffmpeg.
English-only by design; the model map has a single entry. (Additional
Ollama models could be added to the map later — it is a dict, `MODEL_MAP`,
in the app's `translation.py`; no extra build.)

Runs natively on macOS (uv venv + launchd), like every other malcolm
service: Docker on malcolm lives inside the Colima VM, whose dockerd has
no host LAN interface, so the former compose publish of
`192.168.1.99:8001` failed with `cannot assign requested address`
(run_e4222c90d412). A native service binds the LAN IP directly; the role
no longer touches Docker or Colima.

## Endpoints

| Endpoint              | Behaviour                                                             |
|-----------------------|-----------------------------------------------------------------------|
| `POST /v1/audio/speech` | OpenAI-dialect in, Phonon audio out. See format table below.        |
| `GET /v1/models`      | Lists the logical model names served (`phonon`).                      |
| `GET /health`         | Always 200; body reports Ollama reachability (probe of `/api/tags`).  |

### Response format translation

| `response_format` | What the proxy does                         | Result MIME              |
|-------------------|---------------------------------------------|--------------------------|
| `wav`             | Passes Ollama WAV through unchanged         | `audio/wav`              |
| `pcm`             | Strips the RIFF header (raw s16le 24 kHz)   | `application/octet-stream` |
| `opus`            | ffmpeg → `-c:a libopus -f ogg` (64k)        | `audio/opus`             |
| `mp3`             | ffmpeg → `-f mp3 -b:a 64k`                  | `audio/mpeg`             |
| `aac`             | ffmpeg → `-c:a aac -f adts` (64k)           | `audio/aac`              |
| `flac`            | ffmpeg → `-f flac`                          | `audio/flac`             |
| anything else     | HTTP 400                                    | —                        |

### Model and voice mapping

- `model: phonon` → Ollama `phonon:latest`. Every other value — including
  OpenAI's `"default"` or the gateway's leftovers — collapses to the same
  `phonon:latest`, so Ollama's 404-on-unknown-model behaviour is never
  reached.
- `voice`: always synthesised with Ollama's `"default"`; OpenAI voice
  names (e.g. `alloy`) are logged with the request and discarded. Ollama
  400s on any other voice name; the proxy is the absorption layer.
- `input` is passed through; emoji are stripped (`*_\`` emphasis and code
  markers too) so the synthesis engine never reads them aloud. Emoji
  stripping can be turned off with
  `system_tts_phonon_adapter_strip_emojis: false`.
- Synthesis input text is never logged — only lengths and resolved names.

Defaults request ffmpeg at 64 kbit/s mono, which is more than enough for
24 kHz speech and keeps payloads small on the LAN.

## Deployment

Native macOS launchd service, mirroring the proven pattern in
`roles/system-speech-to-speech/` (uv venv + LaunchAgent). Docker on
malcolm runs inside the Colima VM and dockerd there cannot bind the
*host* LAN interface — compose publishing `192.168.1.99:8001` failed with
`cannot assign requested address` (run_e4222c90d412), while Ollama
(:11434) and speech-to-speech (:8765) have always bound the LAN IP
natively. So the adapter now does the same, and the role carries no
Docker/Colima dependency at all.

Rendered to `{{ system_tts_phonon_adapter_base_dir }}/` (`/opt/awfulwoman/tts-phonon-adapter/`)
on malcolm: `app/` (app code, pinned `requirements.txt`), `venv/`
(uv-managed, Python 3.12, installs the pinned fastapi/httpx/uvicorn set),
`logs/` and a `check.sh` acceptance script. The LaunchAgent
`com.awfulwoman.tts-phonon-adapter.plist` (in the user's
`Library/LaunchAgents`, `RunAtLoad` + `KeepAlive`) runs uvicorn from the
venv, binding `{{ bind }}:{{ port }}` directly. ffmpeg is ensured via
Homebrew, installed only when missing (brew installs are slow). App or
plist changes reload the agent (`launchctl unload`/`load`, the S2S
pattern); launchd restarts the process if it ever dies.

| Variable (defaults)                                      | Value / meaning                        |
|----------------------------------------------------------|----------------------------------------|
| `system_tts_phonon_adapter_port`                         | `8001` — bound natively by uvicorn     |
| `system_tts_phonon_adapter_bind_host`                    | `{{ host_ipv4 }}` — LAN bind, never 0.0.0.0 |
| `system_tts_phonon_adapter_base_dir`                     | Deployment root (app/, venv/, logs/, check.sh) |
| `system_tts_phonon_adapter_ollama_base_url`              | `http://{{ host_ipv4 }}:11434` — Ollama upstream |
| `system_tts_phonon_adapter_*_timeout`/`_retries`         | Ollama 10 s, ffmpeg 5 s, health 2 s, 1 retry |
| `system_tts_phonon_adapter_strip_emojis`                 | `true`                                 |

Uvicorn binds `{{ bind }}:{{ port }}` directly on macOS — no container
layer, no port publishing. The only host dependency is the same-machine
Ollama upstream (the LAN address keeps parity with the previous Docker
deployment; loopback would work equally well now).

Deploy:

```
ansible-playbook playbooks/hosts/apple-macmini-m4-16gb-malcolm/core.yaml --tags system-tts-phonon-adapter
```

## Acceptance checks

After deployment (`check.sh` also ships to the deploy dir):

```
BASE_URL=http://192.168.1.99:8001 /opt/awfulwoman/tts-phonon-adapter/check.sh
```

Covers health + Ollama reachability, the Ollama-400 regression (opus with
`voice: alloy` must return 200 Ogg Opus), mp3/wav/pcm/aac/flac translations,
MIME types, RIFF stripping (pcm), 400 on unknown formats, and the models
listing. English-only: the model map has the single `phonon` entry, so no
German acceptance test exists (scope decision 2026-12-21 — German TTS is
explicitly out of scope).

Unit tests (`tests/test_tts_phonon_adapter.py`, run in CI against the
stdlib-only part) live repo-side; CI needs no Ollama.

## Gateway wiring (deployment note)

Post-merge, the supervisor points the Hermes gateway at the adapter in
the live config (which this repo does not manage):

```
tts:
  provider: openai
  openai:
    base_url: "http://192.168.1.99:8001/v1"
    model: "phonon"
```

## Notes

- Latency on malcolm (2026-12-21, English, `phonon:latest`, full
  sentence, native Ollama): 0.14 s. The 0.19 s figure measured earlier
  for the gated 40M German model is reference-only — German is out of
  scope and the map does not serve it.
- Ollama is reached natively over the host LAN IP (the same address the
  previous Docker deployment used — loopback would work equally now);
  `OLLAMA_NUM_PARALLEL: 4` and `OLLAMA_KEEP_ALIVE: -1` on malcolm
  cover the adapter's light concurrency (two simultaneous requests), and
  the proxy adds a single retry on transient upstream failures.
- No authentication: the service binds the LAN address only and the port
  is not forwarded.
