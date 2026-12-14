# system-ollama

Installs and configures [Ollama](https://ollama.com/) as a background service, and pulls a configurable list of models.

## What it does

- **Ubuntu/Debian**: installs Ollama via the official `install.sh` script and manages it as a systemd service. Deploys a systemd drop-in (`override.conf`) for environment variables.
- **macOS**: installs Ollama via Homebrew and manages it as a per-user `launchd` LaunchAgent (`com.awfulwoman.ollama`), removing any Homebrew-created Ollama service plists (`system_ollama_brew_plists`) on every run so only `com.awfulwoman.ollama` serves.
- Waits for the Ollama API (`127.0.0.1:11434`) to be ready, then pulls each model listed in `system_ollama_models`.

Deployed on malcolm, which carries the model list and the `OLLAMA_*` environment in `inventory/host_vars/apple-macmini-m4-16gb-malcolm/core.yaml`.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `system_ollama_models` | `[]` | Model names to pull, for example `["llama3", "qwen2.5"]` |
| `system_ollama_env` | `{}` | Environment variables for the Ollama service, for example `OLLAMA_HOST`, `OLLAMA_KEEP_ALIVE` |
| `system_ollama_bin` | platform-appropriate Homebrew / `/usr/local/bin` path | Path to the `ollama` binary |
| `system_ollama_brew_plists` | Homebrew's ollama plists (old and current naming) | macOS service plists removed on every run |

## Deploy

```bash
ansible-playbook playbooks/hosts/apple-macmini-m4-16gb-malcolm/core.yaml --tags system-ollama
```

Runs on macOS (launchd) and Ubuntu/Debian (systemd); only malcolm uses it today.
