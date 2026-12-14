# LibreTranslate

[LibreTranslate](https://libretranslate.com) is a free and open-source machine translation API with a web UI — a self-hosted alternative to Google Translate or DeepL. The role clones the LibreTranslate source from GitHub into `{{ composition_config }}/src` and builds the Docker image locally from the upstream Dockerfile on every deploy.

API keys are enabled (`LT_API_KEYS=true`); the key database lives in `{{ composition_config }}/apikeys`. Language models download into `{{ composition_config }}/models` on first use and refresh on start (`LT_UPDATE_MODELS=true`). A `post_start` hook fixes ownership of the model and API-key directories after container start. Internal port 5000; exposed via Traefik at `translate.{{ domainname_infra }}`.

## Data

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/src` | Cloned LibreTranslate source (build context) |
| `{{ composition_config }}/models` | Downloaded language models |
| `{{ composition_config }}/apikeys` | API key database |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=libretranslate
```

## DNS

Registers subdomain: `translate`
